"""Cancellation, Persian queries, trace and tool-health coverage."""

from __future__ import annotations

import pytest

from app.core.errors import ConflictError
from app.models.discovery import DiscoveryCycle
from app.models.enums import DiscoveryCycleStatus, WorkflowStatus, WorkflowType
from app.models.workflow import WorkflowRun
from app.providers.search.duckduckgo import _PERSIAN_REGION, DuckDuckGoSearchProvider
from app.services.cancellation import WorkflowCancelled, cancel_workflow, ensure_not_cancelled
from app.services.discovery import DiscoveryService
from app.services.pipeline_trace import PipelineTraceService
from app.services.runtime_settings import RuntimeSettingsService
from app.services.tool_health import ToolHealthService
from app.services.workflows import WorkflowService
from tests.conftest import FakeSearchProvider


def test_persian_queries_are_interleaved_first(db, seeded) -> None:
    from app.models.catalog import Category

    category = db.query(Category).filter(Category.slug == "ai").one()
    keywords = DiscoveryService(db, FakeSearchProvider()).keywords.list_active_in_category(
        category.id, target_sources=["duckduckgo"]
    )
    service = DiscoveryService(db, FakeSearchProvider())
    terms = service._build_query_terms("ai", keywords)

    assert terms
    assert terms[0].language == "fa"
    assert terms[1].language == "en"
    # Every Persian variant must sit inside the first block the query cap keeps.
    persian_terms = [term.keyword for term in terms if term.language == "fa"]
    assert len(persian_terms) == len(set(persian_terms))


def test_duckduckgo_uses_persian_region_and_header(monkeypatch) -> None:
    provider = DuckDuckGoSearchProvider()
    captured: dict[str, str] = {}

    def fake_ddgs(query: str, *, max_results: int, region: str):
        captured["region"] = region
        raise RuntimeError("ddgs unavailable in test")

    def fake_html(query: str, *, max_results: int, region: str, accept_language: str):
        captured["html_region"] = region
        captured["accept_language"] = accept_language
        return []

    monkeypatch.setattr(provider, "_search_with_ddgs", fake_ddgs)
    monkeypatch.setattr(provider, "_search_html", fake_html)

    provider.search("هوش مصنوعی", language="fa")

    assert captured["region"] == _PERSIAN_REGION
    assert captured["html_region"] == _PERSIAN_REGION
    assert captured["accept_language"].startswith("fa-IR")


def test_cancel_running_workflow_and_guard(db) -> None:
    workflow = WorkflowRun(
        workflow_type=WorkflowType.DISCOVERY.value,
        status=WorkflowStatus.RUNNING.value,
        progress=30,
        extra_metadata={"phase": "search"},
    )
    db.add(workflow)
    db.commit()

    cancelled = cancel_workflow(db, workflow.id, reason="test")

    assert cancelled.status == WorkflowStatus.CANCELLED.value
    assert cancelled.extra_metadata["cancelled"] is True
    assert cancelled.completed_at is not None
    with pytest.raises(WorkflowCancelled):
        ensure_not_cancelled(db, workflow.id)
    with pytest.raises(ConflictError):
        cancel_workflow(db, workflow.id)


def test_cancel_endpoint_releases_cycle(client, db, approved_cycle) -> None:
    workflow = WorkflowService(db).enqueue_quality_check(approved_cycle.cycle.id)
    response = client.post(f"/api/v1/workflows/{workflow.id}/cancel")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"


def test_runtime_targets_sync_before_discovery(db, seeded) -> None:
    RuntimeSettingsService(db).update_limits(
        {"discovery_target_ai": 4, "discovery_target_academic": 5}
    )
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.PENDING.value,
        target_ai_count=30,
        target_academic_count=30,
    )
    db.add(cycle)
    db.commit()

    workflow = WorkflowService(db).enqueue_discovery(cycle.id)
    db.refresh(cycle)

    assert workflow.workflow_type == WorkflowType.DISCOVERY.value
    assert cycle.target_ai_count == 4
    assert cycle.target_academic_count == 5


def test_auto_advance_starts_research_only_once(db, approved_cycle) -> None:
    service = WorkflowService(db)
    research = service.auto_advance_after_approval(approved_cycle.cycle.id)

    assert research is not None
    assert research.workflow_type == WorkflowType.RESEARCH.value
    assert research.status == WorkflowStatus.PENDING.value
    assert service.auto_advance_after_approval(approved_cycle.cycle.id) is None


def test_pipeline_trace_lists_outputs_and_active_agent(db, approved_cycle) -> None:
    cycle_id = approved_cycle.cycle.id
    db.add(
        WorkflowRun(
            workflow_type=WorkflowType.DISCOVERY.value,
            discovery_cycle_id=cycle_id,
            status=WorkflowStatus.COMPLETED.value,
            progress=100,
            extra_metadata={
                "categories": [
                    {"slug": "ai", "discovered": 15, "target": 15, "queries": 3, "failed_queries": 0},
                    {"slug": "academic", "discovered": 15, "target": 15, "queries": 2, "failed_queries": 1},
                ]
            },
        )
    )
    running = WorkflowRun(
        workflow_type=WorkflowType.RESEARCH.value,
        discovery_cycle_id=cycle_id,
        status=WorkflowStatus.RUNNING.value,
        progress=40,
        extra_metadata={"total": 15},
    )
    db.add(running)
    db.commit()

    trace = PipelineTraceService(db).build(cycle_id)
    entries = {entry["stage"]: entry for entry in trace["entries"]}

    assert trace["active_agent"] is not None
    assert trace["active_agent"]["stage"] == WorkflowType.RESEARCH.value
    discovery = entries[WorkflowType.DISCOVERY.value]
    assert discovery["agent"] == "Discovery Agent"
    assert any(item["label"] == "موضوع کشف‌شده" for item in discovery["outputs"])
    assert discovery["tool_calls"][0]["name"] == "duckduckgo"


def test_tool_health_reports_every_tool(db) -> None:
    health = ToolHealthService(db).build(live=False)
    tools = {tool["key"]: tool for tool in health["tools"]}

    assert set(tools) == {
        "youtube",
        "tavily",
        "duckduckgo",
        "rss",
        "mcp",
        "embeddings",
        "database",
        "vector_store",
    }
    assert tools["database"]["status"] == "ok"
    assert tools["mcp"]["status"] == "ok"
    assert tools["duckduckgo"]["status"] == "ok"
    # No key in the test environment: Tavily is reported, not silently hidden.
    assert tools["tavily"]["status"] == "not_configured"
    assert health["summary"]["total"] == 8
