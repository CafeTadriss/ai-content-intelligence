"""HTTP API integration tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_and_catalog_endpoints(client: TestClient, seeded) -> None:
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/health/live").json()["status"] == "alive"
    assert client.get("/health/ready").json()["status"] == "ready"

    categories = client.get("/api/v1/categories").json()
    assert {category["slug"] for category in categories} == {"ai", "academic"}

    keywords = client.get("/api/v1/keywords").json()
    assert keywords["total"] == 58

    courses = client.get("/api/v1/courses").json()
    assert courses["total"] == 17


def test_writer_config_exposes_independent_prompts(client: TestClient) -> None:
    response = client.get("/api/v1/writer-config")
    assert response.status_code == 200
    payload = response.json()
    assert payload["provider"] == "mock"
    prompt_names = {writer["prompt_name"] for writer in payload["writers"]}
    assert prompt_names == {"telegram_ai", "telegram_academic", "reels", "blog", "youtube"}
    for writer in payload["writers"]:
        assert writer["prompt_files"]
        assert writer["prompt_version"] == 1


def test_writer_config_exposes_search_strategy_without_secrets(client: TestClient) -> None:
    response = client.get("/api/v1/writer-config")
    assert response.status_code == 200
    search = response.json()["search"]

    assert search["primary_provider"] == "tavily"
    assert search["fallback_provider"] == "duckduckgo"
    assert search["strategy"] == "primary_then_fallback"
    assert search["max_credits_per_run"] == 20
    # The test environment has no key: the effective chain must say so and no
    # secret material may appear anywhere in the payload.
    assert search["tavily_configured"] is False
    assert search["effective_primary_provider"] == "duckduckgo"
    assert search["effective_fallback_provider"] is None
    assert "api_key" not in search


def test_full_content_api_flow(client: TestClient, approved_cycle) -> None:
    cycle_id = approved_cycle.cycle.id

    start = client.post(f"/api/v1/cycles/{cycle_id}/content/start")
    assert start.status_code == 202
    assert start.json()["status"] in {"pending", "running", "completed"}

    progress = client.get(f"/api/v1/cycles/{cycle_id}/content").json()
    assert progress["generated_total"] == 72
    assert progress["totals"]["telegram"] == 30
    assert progress["totals"]["instagram_reels"] == 14
    assert progress["totals"]["blog"] == 14
    assert progress["totals"]["youtube"] == 14

    packages = client.get(f"/api/v1/cycles/{cycle_id}/content/packages").json()
    assert len(packages) == 30

    items = client.get(f"/api/v1/cycles/{cycle_id}/content/items").json()
    assert items["total"] == 72
    assert len(items["items"]) == 72
    first = items["items"][0]

    detail = client.get(f"/api/v1/content/items/{first['id']}").json()
    assert detail["research_brief_version"] == 1

    start_quality = client.post(f"/api/v1/cycles/{cycle_id}/quality/start")
    assert start_quality.status_code == 202
    quality = client.get(f"/api/v1/cycles/{cycle_id}/quality").json()
    assert quality["items"] == 72
    assert quality["passed"] + quality["failed"] == 72

    review_target = client.get(
        f"/api/v1/cycles/{cycle_id}/content/items",
        params={"status": "review", "limit": 1},
    ).json()["items"][0]
    review = client.post(
        f"/api/v1/content/items/{review_target['id']}/review",
        json={
            "reviewer_id": "qa-reviewer",
            "decision": "approved",
            "review_note": "approved in API test",
        },
    )
    assert review.status_code == 200
    assert review.json()["status"] == "approved"

    export = client.get(
        f"/api/v1/cycles/{cycle_id}/export",
        params={"format": "json", "status": "approved"},
    )
    assert export.status_code == 200
    exported = export.json()
    assert len(exported) == 1
    assert exported[0]["id"] == review_target["id"]

    dashboard = client.get(f"/api/v1/cycles/{cycle_id}/dashboard").json()
    assert dashboard["pipeline"]["discovery_total"] == 60
    assert dashboard["pipeline"]["approved"] == {"ai": 15, "academic": 15}
    assert dashboard["pipeline"]["reels"] == {"ai": 7, "academic": 7}
    assert dashboard["pipeline"]["long_form"] == {"ai": 7, "academic": 7}
    assert dashboard["pipeline"]["research_completed"] == 30
    assert dashboard["content_totals"]["telegram"] == 30


def test_editing_and_review_transitions(client: TestClient, approved_cycle) -> None:
    cycle_id = approved_cycle.cycle.id
    client.post(f"/api/v1/cycles/{cycle_id}/content/start")
    item = client.get(
        f"/api/v1/cycles/{cycle_id}/content/items",
        params={"limit": 1},
    ).json()["items"][0]

    edit = client.patch(
        f"/api/v1/content/items/{item['id']}",
        json={"title": "عنوان ویرایش‌شده", "body": item["body"] + "\n\nیک جمله‌ی تکمیلی برای آزمون."},
    )
    assert edit.status_code == 200
    assert edit.json()["title"] == "عنوان ویرایش‌شده"
    assert edit.json()["status"] == "generated"

    check = client.post(f"/api/v1/content/items/{item['id']}/quality-check")
    assert check.status_code == 200
    assert check.json()["checks"]

    decision = client.post(
        f"/api/v1/content/items/{item['id']}/review",
        json={"reviewer_id": "editor", "decision": "changes_requested", "review_note": "needs polish"},
    )
    assert decision.status_code == 200
    assert decision.json()["status"] == "review"

    counts = client.get(f"/api/v1/cycles/{cycle_id}/content/items").json()
    assert counts["total"] == 72
