"""End-to-end cycle driven entirely through the HTTP API.

The test configures small runtime limits from the writer-config screen, feeds the
cycle with manual sources (priority 1), and then runs discovery, approval,
research, selections, content generation and quality control with fake network
providers. Finally it exercises the publishing gate: the same topic with the
same angle is forbidden, while an explicit distinctness note allows a new angle.
"""

from __future__ import annotations

from sqlalchemy import func, select

import app.services.workflows as workflows_module
from app.models.content import ContentItem
from app.models.discovery import Topic
from app.models.embeddings import PublishedContent


def _limits() -> dict[str, int]:
    return {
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
        "content_processes": 1,
    }


def test_cycle_end_to_end_with_manual_sources_and_duplicate_gate(
    client,
    db,
    seeded,
    fake_search,
    fake_fetcher,
    fake_extractor,
    monkeypatch,
) -> None:
    # All network access is replaced with deterministic fakes; the rest of the
    # stack (routes, services, database, pgvector) is real.
    monkeypatch.setattr(workflows_module, "build_search_provider", lambda settings, **kwargs: fake_search)
    monkeypatch.setattr(
        "app.providers.fetch.safe_http.SafeWebFetcher",
        lambda **kwargs: fake_fetcher,
    )
    monkeypatch.setattr(
        "app.providers.extraction.trafilatura.TrafilaturaExtractor",
        lambda *args, **kwargs: fake_extractor,
    )

    # 1. Small, configurable limits from the writer-config screen.
    limits_response = client.put("/api/v1/writer-config/limits", json=_limits())
    assert limits_response.status_code == 200, limits_response.text
    assert limits_response.json()["values"]["discovery_target_ai"] == 2

    # 2. A new cycle inherits the runtime discovery targets.
    cycle_response = client.post("/api/v1/cycles", json={})
    assert cycle_response.status_code == 201, cycle_response.text
    cycle = cycle_response.json()
    assert cycle["target_ai_count"] == 2
    assert cycle["target_academic_count"] == 2
    cycle_id = cycle["id"]

    categories = client.get("/api/v1/categories").json()
    category_by_slug = {item["slug"]: item for item in categories}
    ai_id = category_by_slug["ai"]["id"]
    academic_id = category_by_slug["academic"]["id"]

    # 3. Manual sources (priority 1) before any automated discovery runs.
    manual_sources = [
        (ai_id, "منبع دستی هوش مصنوعی یک", "کاربرد مدل‌های زبانی در آموزش"),
        (ai_id, "منبع دستی هوش مصنوعی دو", "ارزیابی خروجی مدل‌ها در کلاس"),
        (academic_id, "منبع دستی آکادمیک یک", "روش پژوهش کیفی در آموزش"),
        (academic_id, "منبع دستی آکادمیک دو", "طراحی مطالعه طولی دانشگاهی"),
    ]
    for category_id, title, body in manual_sources:
        added = client.post(
            f"/api/v1/cycles/{cycle_id}/sources",
            json={"category_id": category_id, "title": title, "text": f"{body}. متن توضیحی برای پژوهش."},
        )
        assert added.status_code == 201, added.text
        source = next(item for item in added.json()["items"] if item["title"] == title)
        assert source["priority"] == 1
        assert source["raw_metadata"]["duplicate_check"]["status"] in {
            "unique",
            "allowed_with_note",
            "forbidden",
        }

    attached = client.get(f"/api/v1/cycles/{cycle_id}/sources").json()
    assert attached["total"] == 4

    # 4. Discovery consumes the manual sources first and completes at target.
    discovery_start = client.post(f"/api/v1/cycles/{cycle_id}/discovery/start")
    assert discovery_start.status_code == 202, discovery_start.text
    progress = client.get(f"/api/v1/cycles/{cycle_id}/discovery").json()
    assert progress["status"] == "completed", progress
    assert progress["total_discovered"] == 4
    assert [item["shortage"] for item in progress["categories"]] == [0, 0]

    # 5. Approve exactly the configured 2 + 2 topics.
    topics = client.get(f"/api/v1/cycles/{cycle_id}/topics", params={"limit": 100}).json()["items"]
    assert len(topics) == 4
    decisions = [
        {"topic_id": topic["id"], "decision": "approved", "review_note": None}
        for topic in topics
    ]
    approval = client.post(
        f"/api/v1/cycles/{cycle_id}/approvals",
        json={"reviewer_id": "e2e", "decisions": decisions},
    )
    assert approval.status_code == 200, approval.text
    assert approval.json()["is_complete"] is True
    assert approval.json()["required"] == {"ai": 2, "academic": 2}

    ai_topics = [topic for topic in topics if topic["category_slug"] == "ai"]
    academic_topics = [topic for topic in topics if topic["category_slug"] == "academic"]
    assert len(ai_topics) == len(academic_topics) == 2

    # 6. Research with fake search + fetch + extraction.
    research_start = client.post(f"/api/v1/cycles/{cycle_id}/research/start")
    assert research_start.status_code == 202, research_start.text
    research = client.get(f"/api/v1/cycles/{cycle_id}/research").json()
    assert research["completed"] == 4, research

    # 7. Submit the reels and long-form selections.
    for selection_type, selected in (
        ("reels", [ai_topics[0]["id"], academic_topics[0]["id"]]),
        ("long_form", [ai_topics[1]["id"], academic_topics[1]["id"]]),
    ):
        submitted = client.post(
            f"/api/v1/cycles/{cycle_id}/selections/{selection_type}/submit",
            json={"reviewer_id": "e2e", "topic_ids": selected},
        )
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["submitted"] is True

    # 8. Content generation derives its expected counts from the same limits.
    content_start = client.post(f"/api/v1/cycles/{cycle_id}/content/start")
    assert content_start.status_code == 202, content_start.text
    content = client.get(f"/api/v1/cycles/{cycle_id}/content").json()
    assert content["expected_total"] == 10, content
    assert content["generated_total"] == 10, content
    assert content["expected_by_channel"] == {
        "telegram": 4,
        "instagram_reels": 2,
        "blog": 2,
        "youtube": 2,
    }

    quality_start = client.post(f"/api/v1/cycles/{cycle_id}/quality/start")
    assert quality_start.status_code == 202, quality_start.text
    quality = client.get(f"/api/v1/cycles/{cycle_id}/quality").json()
    assert quality["items"] == 10

    # 9. Publishing gate. Telegram items share a channel, so they are the
    #    simplest place to prove both duplicate rules.
    telegram_items = client.get(
        f"/api/v1/cycles/{cycle_id}/content/items",
        params={"channel": "telegram", "limit": 50},
    ).json()["items"]
    assert len(telegram_items) == 4
    item_by_topic = {item["topic_id"]: item for item in telegram_items}
    first = item_by_topic[ai_topics[0]["id"]]
    second = item_by_topic[ai_topics[1]["id"]]

    # First approval is unique and is stored in the vector archive.
    approved_first = client.post(
        f"/api/v1/content/items/{first['id']}/review",
        json={"reviewer_id": "e2e", "decision": "approved", "review_note": "first"},
    )
    assert approved_first.status_code == 200, approved_first.text
    assert approved_first.json()["status"] == "approved"

    # Rule 1: identical title/body in the same channel with the same angle is
    # forbidden even when a distinctness note is supplied.
    db.expire_all()
    first_topic = db.get(Topic, first["topic_id"])
    second_topic = db.get(Topic, second["topic_id"])
    assert first_topic is not None and second_topic is not None
    second_topic.content_angle = first_topic.content_angle
    db.commit()

    edited = client.patch(
        f"/api/v1/content/items/{second['id']}",
        json={"title": first["title"], "body": first["body"]},
    )
    assert edited.status_code == 200, edited.text

    forbidden = client.post(
        f"/api/v1/content/items/{second['id']}/review",
        json={
            "reviewer_id": "e2e",
            "decision": "approved",
            "distinctness_note": "یادداشت تمایز عمداً نوشته شده است تا نشان دهد قاعده اول قابل نقض نیست.",
        },
    )
    assert forbidden.status_code == 422, forbidden.text
    assert forbidden.json()["error"]["details"]["status"] == "forbidden"

    # Rule 2: the editor now states a genuinely different angle. The note is
    # mandatory, so the first attempt without a note is rejected.
    db.expire_all()
    second_topic = db.get(Topic, second["topic_id"])
    assert second_topic is not None
    second_topic.content_angle = "زاویه کاملاً متفاوت با تمرکز بر هزینه اجرا و پیاده‌سازی سازمانی"
    db.commit()

    same_topic_no_note = client.post(
        f"/api/v1/content/items/{second['id']}/review",
        json={"reviewer_id": "e2e", "decision": "approved"},
    )
    assert same_topic_no_note.status_code == 422, same_topic_no_note.text
    details = same_topic_no_note.json()["error"]["details"]
    assert details["status"] == "allowed_with_note"
    assert details["requires_distinctness_note"] is True

    # With an explicit difference the new angle is allowed and stored.
    allowed = client.post(
        f"/api/v1/content/items/{second['id']}/review",
        json={
            "reviewer_id": "e2e",
            "decision": "approved",
            "distinctness_note": "این نسخه بر کاربرد عملی در کلاس تمرکز دارد و نه تعریف نظری موضوع.",
        },
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["status"] == "approved"

    db.expire_all()
    stored = db.scalar(select(func.count()).select_from(PublishedContent))
    assert stored == 2
    metadata = db.scalars(select(PublishedContent.extra_metadata)).all()
    assert all(item["origin"] == "content_approval" for item in metadata)

    # 10. Monitoring reflects the completed stages.
    monitoring = client.get(f"/api/v1/cycles/{cycle_id}/monitoring").json()
    assert monitoring["overall_status"] != "failed"
    stages = {stage["key"]: stage for stage in monitoring["stages"]}
    assert stages["discovery"]["status"] == "completed"
    assert stages["publishing"]["detail"]["approved"] >= 2
    assert monitoring["sources"]["attached"] == 4

    # Sanity: the approved items are the only rows marked approved.
    db.expire_all()
    approved_items = db.scalar(
        select(func.count())
        .select_from(ContentItem)
        .where(ContentItem.discovery_cycle_id == cycle_id, ContentItem.status == "approved")
    )
    assert approved_items == 2
