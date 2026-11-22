"""Phase 1: bounded content revision loop."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.content import ContentItem
from app.models.intelligence import ContentRevision
from app.services.revision import RevisionService


@pytest.fixture()
def generated_item(generated_content_item) -> ContentItem:
    return generated_content_item


def test_revision_snapshots_and_increments(db, generated_item) -> None:
    service = RevisionService(db)
    original_body = generated_item.body
    revised = service.request_revision(
        generated_item.id,
        feedback="لحن را رسمی‌تر کن و به یک مثال عملی اشاره کن.",
        actor="reviewer-1",
    )
    assert revised.revision_count == 1
    assert revised.status == "generated"

    revisions = service.list_revisions(generated_item.id)
    assert len(revisions) == 1
    assert revisions[0].version == 1
    assert "لحن را رسمی‌تر کن" in (revisions[0].feedback or "")
    # The snapshot preserved what existed before regeneration.
    assert revisions[0].body == original_body


def test_revision_is_bounded(db, generated_item) -> None:
    from app.core.config import get_settings

    service = RevisionService(db)
    max_revisions = get_settings().content_max_revisions
    for index in range(max_revisions):
        service.request_revision(generated_item.id, feedback=f"بازخورد شماره‌ی {index + 1}", actor="reviewer-1")

    with pytest.raises(Exception) as excinfo:
        service.request_revision(generated_item.id, feedback="یک بازخورد اضافه", actor="reviewer-1")
    assert "maximum" in str(excinfo.value)
    assert len(service.list_revisions(generated_item.id)) == max_revisions


def test_final_decision_blocks_revision(db, generated_content_item) -> None:
    item = generated_content_item
    item.status = "approved"
    db.commit()
    service = RevisionService(db)
    with pytest.raises(Exception) as excinfo:
        service.request_revision(item.id, feedback="تغییر", actor="reviewer-1")
    assert "final human decision" in str(excinfo.value)


def test_revision_api_round_trip(client, db, generated_content_item) -> None:
    item = generated_content_item
    response = client.post(
        f"/api/v1/content/items/{item.id}/revisions",
        json={"reviewer_id": "reviewer-1", "feedback": "مقدمه را کوتاه‌تر کن."},
    )
    assert response.status_code == 202
    listing = client.get(f"/api/v1/content/items/{item.id}/revisions")
    assert listing.status_code == 200
    body = listing.json()
    assert body["item_id"] == str(item.id)
    assert len(body["revisions"]) == 1
    assert "مقدمه را کوتاه‌تر" in body["revisions"][0]["feedback"]
