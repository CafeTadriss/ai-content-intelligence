"""Phase 6: policy-driven orchestration — automatic transitions + audit.

The product default is full automation of low-risk stage transitions: with no
``automation_policies`` rows, the next mechanical stage starts once a human gate
completes. An explicit row can disable one transition but the human gates (topic
approval, selections, content review, publishing approval) are never automated.
Every automatic transition writes an ``audit_events`` row with
``actor="system"``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.automation import AutomationPolicy
from app.models.content import ContentItem
from app.models.discovery import DiscoveryCycle
from app.models.editorial import ContentSelection
from app.models.enums import (
    ContentItemStatus,
    DiscoveryCycleStatus,
    WorkflowStatus,
    WorkflowType,
)
from app.models.intelligence import AuditEvent
from app.models.workflow import WorkflowRun
from app.services.automation import AutomationPolicyService
from app.services.runtime_settings import RuntimeSettingsService
from app.services.workflows import WorkflowService, execute_content_generation_workflow
from tests.conftest import _headers
from tests.factories import _brief, _category, _topic

# -------------------------------------------------------------------- helpers


def _light_cycle(db: Session, topic_count: int = 1) -> DiscoveryCycle:
    category = _category(db, "ai")
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.COMPLETED.value,
        target_ai_count=topic_count,
        target_academic_count=0,
        category_targets={},
    )
    db.add(cycle)
    db.flush()
    for index in range(1, topic_count + 1):
        topic = _topic(db, cycle, category, f"موضوع خودکارسازی شماره‌ی {index}", 90.0 - index)
        _brief(db, topic)
        # Submitted reels + long-form rows make the editorial state "ready" so
        # the selections→generation policy may fire (both targets default to
        # non-zero; a type with a target must have submitted rows).
        for selection_type in ("reels", "long_form"):
            db.add(
                ContentSelection(
                    topic_id=topic.id,
                    discovery_cycle_id=cycle.id,
                    selection_type=selection_type,
                    category_id=topic.category_id,
                    is_submitted=True,
                    selected_at=datetime.now(UTC),
                )
            )
    db.commit()
    return cycle


def _pending_workflow(db: Session, cycle_id: uuid.UUID, workflow_type: str) -> WorkflowRun:
    workflow = WorkflowRun(
        workflow_type=workflow_type,
        discovery_cycle_id=cycle_id,
        status=WorkflowStatus.PENDING.value,
        progress=0,
        extra_metadata={},
    )
    db.add(workflow)
    db.commit()
    return workflow


def _enable(db: Session, transition: str) -> None:
    AutomationPolicyService(db).set_enabled(transition, enabled=True, updated_by="test")
    db.commit()


def _transition_event(db: Session) -> AuditEvent | None:
    return db.scalar(select(AuditEvent).where(AuditEvent.event_type == "automation.transition"))


# ------------------------------------------------------------------ policy API


def test_policies_default_to_enabled(client) -> None:
    response = client.get("/api/v1/automation-policies")
    assert response.status_code == 200, response.text
    payload = response.json()
    transitions = {row["transition"] for row in payload["policies"]}
    assert transitions == {"selections_to_generation", "generation_to_quality"}
    assert all(row["enabled"] is True for row in payload["policies"])
    assert payload["human_gates_note"]


def test_update_requires_admin(rbac_client) -> None:
    client, tokens, _ = rbac_client
    body = {"policies": [{"transition": "generation_to_quality", "enabled": False}]}

    editor = client.put("/api/v1/automation-policies", json=body, headers=_headers(tokens["ai"]))
    assert editor.status_code == 403

    reader = client.get("/api/v1/automation-policies", headers=_headers(tokens["ai"]))
    assert reader.status_code == 200

    admin = client.put("/api/v1/automation-policies", json=body, headers=_headers(tokens["admin"]))
    assert admin.status_code == 200, admin.text
    by_transition = {row["transition"]: row for row in admin.json()["policies"]}
    assert by_transition["generation_to_quality"]["enabled"] is False
    # The absent row keeps the product default (enabled).
    assert by_transition["selections_to_generation"]["enabled"] is True


def test_unknown_transition_is_rejected(client) -> None:
    response = client.put(
        "/api/v1/automation-policies",
        json={"policies": [{"transition": "approve_everything", "enabled": True}]},
    )
    assert response.status_code == 422, response.text
    assert client.get("/api/v1/automation-policies").json()["policies"][0]["enabled"] is True


# ---------------------------------------------------- selections → generation


def test_selections_auto_advance_enabled_by_default(db: Session, seeded) -> None:
    cycle = _light_cycle(db)

    workflow = WorkflowService(db).auto_advance_after_selections(cycle.id)
    assert workflow is not None
    assert workflow.workflow_type == WorkflowType.CONTENT_GENERATION.value
    generator = select(WorkflowRun).where(WorkflowRun.workflow_type == WorkflowType.CONTENT_GENERATION.value)
    assert len(list(db.scalars(generator))) == 1


def test_selections_auto_advance_enqueues_and_audits(db: Session, seeded) -> None:
    cycle = _light_cycle(db)
    _enable(db, "selections_to_generation")
    service = WorkflowService(db)

    workflow = service.auto_advance_after_selections(cycle.id)

    assert workflow is not None
    assert workflow.workflow_type == WorkflowType.CONTENT_GENERATION.value
    assert workflow.status == WorkflowStatus.PENDING.value

    event = _transition_event(db)
    assert event is not None
    assert event.actor == "system"
    assert event.details["transition"] == "selections_to_generation"
    assert event.details["to_workflow_id"] == str(workflow.id)

    # An existing run is never restarted by the automation.
    assert service.auto_advance_after_selections(cycle.id) is None
    generator = select(WorkflowRun).where(WorkflowRun.workflow_type == WorkflowType.CONTENT_GENERATION.value)
    assert len(list(db.scalars(generator))) == 1


def test_selections_auto_advance_ignores_finished_generation(db: Session, seeded) -> None:
    cycle = _light_cycle(db)
    _enable(db, "selections_to_generation")
    db.add(
        WorkflowRun(
            workflow_type=WorkflowType.CONTENT_GENERATION.value,
            discovery_cycle_id=cycle.id,
            status=WorkflowStatus.COMPLETED.value,
            progress=100,
            extra_metadata={},
        )
    )
    db.commit()

    assert WorkflowService(db).auto_advance_after_selections(cycle.id) is None


def test_submit_endpoint_auto_starts_generation_when_enabled(
    client,
    seeded,
    fake_search,
    fake_fetcher,
    fake_extractor,
    monkeypatch,
) -> None:
    """Policy on: the last submitted selection starts generation automatically.

    Everything runs with deterministic fakes over the real API; the generated
    items still sit in ``generated`` awaiting *human* review — the automation
    never touches the review gate.
    """
    import app.services.workflows as workflows_module

    monkeypatch.setattr(workflows_module, "build_search_provider", lambda settings, **kwargs: fake_search)
    monkeypatch.setattr("app.providers.fetch.safe_http.SafeWebFetcher", lambda **kwargs: fake_fetcher)
    monkeypatch.setattr(
        "app.providers.extraction.trafilatura.TrafilaturaExtractor",
        lambda *args, **kwargs: fake_extractor,
    )

    limits = {
        "discovery_target_ai": 2,
        "discovery_target_academic": 2,
        "discovery_results_per_keyword": 2,
        "discovery_max_queries_per_category": 2,
        "approval_target_ai": 2,
        "approval_target_academic": 2,
        "reels_target_ai": 1,
        "reels_target_academic": 1,
        "long_form_target_ai": 1,
        "long_form_target_academic": 1,
        "discovery_processes": 1,
        "content_processes": 2,
    }
    assert client.put("/api/v1/writer-config/limits", json=limits).status_code == 200

    cycle_id = client.post("/api/v1/cycles", json={}).json()["id"]
    categories = {item["slug"]: item for item in client.get("/api/v1/categories").json()}
    for slug, title in (
        ("ai", "منبع دستی هوش مصنوعی یک"),
        ("ai", "منبع دستی هوش مصنوعی دو"),
        ("academic", "منبع دستی آکادمیک یک"),
        ("academic", "منبع دستی آکادمیک دو"),
    ):
        added = client.post(
            f"/api/v1/cycles/{cycle_id}/sources",
            json={"category_id": categories[slug]["id"], "title": title, "text": f"{title}. متن توضیحی برای پژوهش."},
        )
        assert added.status_code == 201, added.text

    assert client.post(f"/api/v1/cycles/{cycle_id}/discovery/start").status_code == 202
    topics = client.get(f"/api/v1/cycles/{cycle_id}/topics", params={"limit": 100}).json()["items"]
    decisions = [{"topic_id": topic["id"], "decision": "approved", "review_note": None} for topic in topics]
    approvals = client.post(
        f"/api/v1/cycles/{cycle_id}/approvals",
        json={"reviewer_id": "e2e", "decisions": decisions},
    )
    assert approvals.status_code == 200, approvals.text

    assert client.post(f"/api/v1/cycles/{cycle_id}/research/start").status_code == 202

    # Enable the policy through the API exactly like the admin UI would.
    assert client.put(
        "/api/v1/automation-policies",
        json={"policies": [{"transition": "selections_to_generation", "enabled": True}]},
    ).status_code == 200

    ai_topics = [topic for topic in topics if topic["category_slug"] == "ai"]
    academic_topics = [topic for topic in topics if topic["category_slug"] == "academic"]

    # The first submit alone is not enough: long-form is still pending, so no
    # generation workflow exists yet.
    reels = client.post(
        f"/api/v1/cycles/{cycle_id}/selections/reels/submit",
        json={"reviewer_id": "e2e", "topic_ids": [ai_topics[0]["id"], academic_topics[0]["id"]]},
    )
    assert reels.status_code == 200, reels.text
    assert client.get(f"/api/v1/cycles/{cycle_id}/content").json()["workflow"] is None

    # The final submit auto-starts generation; TestClient runs the background
    # executor inline, so the cycle is fully generated by the time we look.
    long_form = client.post(
        f"/api/v1/cycles/{cycle_id}/selections/long_form/submit",
        json={"reviewer_id": "e2e", "topic_ids": [ai_topics[1]["id"], academic_topics[1]["id"]]},
    )
    assert long_form.status_code == 200, long_form.text

    content = client.get(f"/api/v1/cycles/{cycle_id}/content").json()
    assert content["workflow"] is not None
    assert content["workflow"]["status"] == "completed", content["workflow"]
    assert content["generated_total"] == 10, content

    items = client.get(f"/api/v1/cycles/{cycle_id}/content/items", params={"limit": 50}).json()["items"]
    assert len(items) == 10
    # Generation → quality is on by default, so items may already be checked or
    # queued for review; the human review gate must still be untouched.
    assert all(
        item["status"]
        in {
            ContentItemStatus.GENERATED.value,
            ContentItemStatus.QUALITY_CHECK.value,
            ContentItemStatus.REVIEW.value,
        }
        for item in items
    )
    assert all(item["status"] != ContentItemStatus.APPROVED.value for item in items)

    with SessionLocal() as event_db:
        event = _transition_event(event_db)
    assert event is not None


# ---------------------------------------------------- generation → quality


def test_auto_quality_after_generation_enabled(db: Session, seeded) -> None:
    cycle = _light_cycle(db)
    _enable(db, "generation_to_quality")
    RuntimeSettingsService(db).update_limits({"content_processes": 2})
    workflow = _pending_workflow(db, cycle.id, WorkflowType.CONTENT_GENERATION.value)

    execute_content_generation_workflow(workflow.id)

    db.expire_all()
    qc = db.scalar(
        select(WorkflowRun)
        .where(
            WorkflowRun.workflow_type == WorkflowType.QUALITY_CHECK.value,
            WorkflowRun.discovery_cycle_id == cycle.id,
        )
        .order_by(WorkflowRun.created_at.desc())
    )
    assert qc is not None, "the quality workflow must be enqueued automatically"
    assert qc.status == WorkflowStatus.COMPLETED.value, qc.status

    event = _transition_event(db)
    assert event is not None
    assert event.actor == "system"
    assert event.details["transition"] == "generation_to_quality"
    assert event.details["from_workflow_id"] == str(workflow.id)
    assert event.details["to_workflow_id"] == str(qc.id)

    item = db.scalar(select(ContentItem).where(ContentItem.discovery_cycle_id == cycle.id))
    assert item is not None
    assert item.status in {
        ContentItemStatus.GENERATED.value,
        ContentItemStatus.QUALITY_CHECK.value,
        ContentItemStatus.REVIEW.value,
    }
    # The human review gate was not auto-approved: no approval decision exists.
    assert item.status != ContentItemStatus.APPROVED.value


def test_auto_quality_can_be_disabled(db: Session, seeded) -> None:
    cycle = _light_cycle(db)
    AutomationPolicyService(db).set_enabled("generation_to_quality", enabled=False, updated_by="test")
    db.commit()
    RuntimeSettingsService(db).update_limits({"content_processes": 1})
    workflow = _pending_workflow(db, cycle.id, WorkflowType.CONTENT_GENERATION.value)

    execute_content_generation_workflow(workflow.id)

    db.expire_all()
    qc = db.scalar(
        select(WorkflowRun).where(
            WorkflowRun.workflow_type == WorkflowType.QUALITY_CHECK.value,
            WorkflowRun.discovery_cycle_id == cycle.id,
        )
    )
    assert qc is None
    item = db.scalar(select(ContentItem).where(ContentItem.discovery_cycle_id == cycle.id))
    assert item is not None
    assert item.status == ContentItemStatus.GENERATED.value
    assert _transition_event(db) is None


def test_failed_generation_never_auto_advances(db: Session, seeded, monkeypatch) -> None:
    """A generation that dies does not start a quality check."""
    from app.core.errors import ProviderError

    class BrokenLLM:
        name = "broken"
        model = "broken-v1"

        def generate(self, *args, **kwargs):
            raise ProviderError("boom")

        def generate_structured(self, *args, **kwargs):
            raise ProviderError("boom")

    # The executors resolve the factory from its own module at call time.
    monkeypatch.setattr("app.providers.llm.build_llm_provider", lambda settings: BrokenLLM())
    cycle = _light_cycle(db)
    _enable(db, "generation_to_quality")
    workflow = _pending_workflow(db, cycle.id, WorkflowType.CONTENT_GENERATION.value)

    execute_content_generation_workflow(workflow.id)

    db.expire_all()
    qc = db.scalar(
        select(WorkflowRun).where(
            WorkflowRun.workflow_type == WorkflowType.QUALITY_CHECK.value,
            WorkflowRun.discovery_cycle_id == cycle.id,
        )
    )
    assert qc is None
    assert _transition_event(db) is None


def test_policy_rows_are_admin_visible_after_update(db: Session, seeded, client) -> None:
    cycle = _light_cycle(db)  # noqa: F841 - keeps the DB fixture alive
    _enable(db, "generation_to_quality")

    payload = client.get("/api/v1/automation-policies").json()
    by_transition = {row["transition"]: row for row in payload["policies"]}
    assert by_transition["generation_to_quality"]["enabled"] is True
    assert by_transition["generation_to_quality"]["updated_by"] == "test"
    assert by_transition["selections_to_generation"]["enabled"] is True
    assert db.scalar(select(AutomationPolicy).where(AutomationPolicy.transition == "generation_to_quality")) is not None
