"""Phase 1: persisted content plan.

The plan that drives generation is persisted and inspectable via
``GET /cycles/{id}/plan`` before any item is written.
"""

from __future__ import annotations

from sqlalchemy import select

from app.models.intelligence import ContentPlan


def test_plan_endpoint_builds_and_persists(client, db, approved_cycle) -> None:
    cycle_id = approved_cycle.cycle.id
    response = client.get(f"/api/v1/cycles/{cycle_id}/plan")
    assert response.status_code == 200
    body = response.json()
    assert body["cycle_id"] == str(cycle_id)
    assert body["total_tasks"] > 0
    assert body["created_by"] == "preview"
    channels = {task["channel"] for task in body["tasks"]}
    assert {"telegram", "instagram_reels", "blog", "youtube"} <= channels

    persisted = db.scalar(select(ContentPlan).where(ContentPlan.discovery_cycle_id == cycle_id))
    assert persisted is not None
    assert persisted.plan["total_tasks"] == body["total_tasks"]


def test_plan_upsert_is_idempotent(client, db, approved_cycle) -> None:
    cycle_id = approved_cycle.cycle.id
    first = client.get(f"/api/v1/cycles/{cycle_id}/plan")
    assert first.status_code == 200
    second = client.get(f"/api/v1/cycles/{cycle_id}/plan")
    assert second.status_code == 200

    rows = list(db.scalars(select(ContentPlan).where(ContentPlan.discovery_cycle_id == cycle_id)))
    assert len(rows) == 1, "the plan snapshot must upsert, not duplicate"
