"""Cycle naming and the real, persisted overview counters."""

from __future__ import annotations


def _category_id(client, slug: str) -> str:
    categories = client.get("/api/v1/categories").json()
    return next(item["id"] for item in categories if item["slug"] == slug)


def test_cycle_name_is_persisted_and_returned(client, seeded) -> None:
    response = client.post(
        "/api/v1/cycles",
        json={"name": "  هفته اول آذر  ", "description": "دور اول تولید محتوا"},
    )
    assert response.status_code == 201, response.text
    cycle = response.json()
    assert cycle["name"] == "هفته اول آذر"
    assert cycle["description"] == "دور اول تولید محتوا"

    detail = client.get(f"/api/v1/cycles/{cycle['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["name"] == "هفته اول آذر"


def test_overview_counters_come_from_persisted_rows(client, seeded) -> None:
    cycle = client.post("/api/v1/cycles", json={"name": "چرخه شمارنده"}).json()
    cycle_id = cycle["id"]
    ai_id = _category_id(client, "ai")

    empty = client.get(f"/api/v1/cycles/{cycle_id}/overview")
    assert empty.status_code == 200, empty.text
    stats = empty.json()["stats"]
    assert stats["sources_total"] == 0
    assert stats["topics_total"] == 0
    assert stats["progress_percent"] == 0
    assert stats["current_stage"] == "ورود منابع"

    added = client.post(
        f"/api/v1/cycles/{cycle_id}/sources",
        json={"category_id": ai_id, "text": "یادداشت منبع دستی برای چرخه", "title": "منبع اول"},
    )
    assert added.status_code == 201, added.text
    assert added.json()["total"] == 1

    after = client.get(f"/api/v1/cycles/{cycle_id}/overview").json()["stats"]
    assert after["sources_total"] == 1
    assert after["progress_percent"] >= 14
    assert after["current_stage"] == "کشف موضوع"

    listing = client.get("/api/v1/cycles/overview").json()
    row = next(item for item in listing["items"] if item["id"] == cycle_id)
    assert row["stats"]["sources_total"] == 1


def test_cycle_name_length_is_validated(client, seeded) -> None:
    response = client.post("/api/v1/cycles", json={"name": "x" * 256})
    assert response.status_code == 422


def test_cycle_bound_submission_attaches_items_to_the_cycle(client, seeded) -> None:
    cycle = client.post("/api/v1/cycles", json={"name": "چرخه ورودی دسته‌ای"}).json()
    ai_id = _category_id(client, "ai")

    submission = client.post(
        "/api/v1/inputs/submissions",
        json={"category_id": ai_id, "cycle_id": cycle["id"], "label": "دسته ورودی"},
    )
    assert submission.status_code == 201, submission.text
    payload = submission.json()
    assert payload["cycle_id"] == cycle["id"]

    item = client.post(
        "/api/v1/inputs/text",
        json={
            "category_id": ai_id,
            "submission_id": payload["id"],
            "text": "متن آزاد برای چرخه که باید به منابع آن متصل شود.",
            "title": "متن اول",
        },
    )
    assert item.status_code == 201, item.text

    sources = client.get(f"/api/v1/cycles/{cycle['id']}/sources").json()
    assert sources["total"] == 1
    assert sources["items"][0]["title"] == "متن اول"

    overview = client.get(f"/api/v1/cycles/{cycle['id']}/overview").json()
    assert overview["stats"]["sources_total"] == 1

    history = client.get("/api/v1/inputs/submissions", params={"cycle_id": cycle["id"]}).json()
    assert history["total"] == 1
    assert history["items"][0]["id"] == payload["id"]


def test_submission_with_unknown_cycle_is_rejected(client, seeded) -> None:
    ai_id = _category_id(client, "ai")
    response = client.post(
        "/api/v1/inputs/submissions",
        json={"category_id": ai_id, "cycle_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert response.status_code == 404
