"""Phase 5: blog platform — lifecycle, sanitization, public visibility, scoping.

The full editorial lifecycle is exercised against real approved blog content
items (no demo data), and every public read is checked to be draft-free.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.enums import ContentChannel, ContentItemStatus, WorkflowStatus
from app.models.workflow import WorkflowRun
from app.providers.llm.mock import MockLLMProvider
from app.repositories.research import ResearchRepository
from app.services.content import ContentGenerationService, ContentTask
from tests.conftest import _headers


def _make_approved_blog_item(db, topic, cycle_id):
    """Generate a blog-channel item through the real service, then approve it."""
    from datetime import UTC, datetime

    from sqlalchemy import update

    brief = ResearchRepository(db).latest_brief_for_topic(topic.id)
    assert brief is not None, "topic must have a research brief"
    # Only one active workflow per (type, cycle) is allowed; finish any running
    # content-generation run left behind by another fixture first.
    db.execute(
        update(WorkflowRun)
        .where(
            WorkflowRun.workflow_type == "content_generation",
            WorkflowRun.discovery_cycle_id == cycle_id,
            WorkflowRun.status.in_(["pending", "running"]),
        )
        .values(status=WorkflowStatus.COMPLETED.value, completed_at=datetime.now(UTC))
    )
    workflow = WorkflowRun(
        workflow_type="content_generation",
        discovery_cycle_id=cycle_id,
        status=WorkflowStatus.RUNNING.value,
        progress=0,
        extra_metadata={"fixture": True},
    )
    db.add(workflow)
    db.commit()
    result = ContentGenerationService(db, llm_provider=MockLLMProvider()).generate_task(
        cycle_id,
        ContentTask(topic=topic, channel=ContentChannel.BLOG, brief=brief),
        workflow=workflow,
    )
    from app.models.content import ContentItem

    db.expire_all()
    item = db.get(ContentItem, result.item_id)
    assert item is not None and item.channel == ContentChannel.BLOG.value
    item.status = ContentItemStatus.APPROVED.value
    db.commit()
    return item


@pytest.fixture()
def approved_blog_item(db, generated_content_item):
    """One approved blog item for the AI topic of the generated fixture."""
    return _make_approved_blog_item(db, generated_content_item.topic, generated_content_item.discovery_cycle_id)


def _create_article(client: TestClient, token: str, item_id: str, **overrides) -> dict:
    payload = {"content_item_id": item_id, "actor": "test-editor", **overrides}
    response = client.post("/api/v1/blog/studio/articles", json=payload, headers=_headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def _publish(client: TestClient, token: str, article_id: str) -> dict:
    client.post(f"/api/v1/blog/studio/articles/{article_id}/submit", json={"actor": "e"}, headers=_headers(token))
    client.post(f"/api/v1/blog/studio/articles/{article_id}/approve", json={"actor": "r"}, headers=_headers(token))
    response = client.post(
        f"/api/v1/blog/studio/articles/{article_id}/publish", json={"actor": "r"}, headers=_headers(token)
    )
    assert response.status_code == 200, response.text
    return response.json()


# ------------------------------------------------------------------ lifecycle


def test_full_publish_lifecycle(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    token = tokens["admin"]

    article = _create_article(client, token, str(approved_blog_item.id))
    assert article["status"] == "draft"
    assert article["slug"], "slug is generated from the title"
    assert "<h2>" in article["body_html"] or "<h1>" in article["body_html"]

    # A draft must never be public.
    assert client.get(f"/api/v1/public/blog/{article['slug']}").status_code == 404
    assert article["slug"] not in client.get("/api/v1/public/blog").text

    submitted = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/submit",
        json={"actor": "editor-1"},
        headers=_headers(token),
    )
    assert submitted.status_code == 200 and submitted.json()["status"] == "in_review"

    approved = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/approve",
        json={"actor": "reviewer-1"},
        headers=_headers(token),
    )
    assert approved.status_code == 200 and approved.json()["status"] == "approved"

    published = _publish(client, token, article["id"])
    assert published["published_at"] is not None

    public = client.get(f"/api/v1/public/blog/{article['slug']}")
    assert public.status_code == 200
    assert public.json()["title"] == article["title"]


def test_publish_without_approval_is_rejected(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    article = _create_article(client, tokens["admin"], str(approved_blog_item.id))

    direct = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/publish",
        json={"actor": "reviewer-1"},
        headers=_headers(tokens["admin"]),
    )
    assert direct.status_code == 422

    # Schedule before approval is equally invalid.
    scheduled = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(), "actor": "editor"},
        headers=_headers(tokens["admin"]),
    )
    assert scheduled.status_code == 422


def test_schedule_and_due_publishing(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    token = tokens["admin"]
    article = _create_article(client, token, str(approved_blog_item.id))

    client.post(f"/api/v1/blog/studio/articles/{article['id']}/submit", json={"actor": "e"}, headers=_headers(token))
    client.post(f"/api/v1/blog/studio/articles/{article['id']}/approve", json={"actor": "r"}, headers=_headers(token))

    past = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) - timedelta(minutes=5)).isoformat(), "actor": "e"},
        headers=_headers(token),
    )
    assert past.status_code == 422, "a schedule time in the past is invalid"

    ok = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(seconds=1)).isoformat(), "actor": "e"},
        headers=_headers(token),
    )
    assert ok.status_code == 200 and ok.json()["status"] == "scheduled"

    # Backdate the schedule so the due tick finds it (time still in the future
    # would simply wait for the next tick).
    from app.db.session import SessionLocal
    from app.models.blog import BlogArticle

    with SessionLocal() as session:
        row = session.get(BlogArticle, article["id"])
        assert row is not None
        row.scheduled_at = datetime.now(UTC) - timedelta(seconds=5)
        session.commit()

    due = client.post("/api/v1/blog/studio/articles/publish-due", headers=_headers(token))
    assert due.status_code == 200
    assert due.json()["count"] == 1

    public = client.get(f"/api/v1/public/blog/{article['slug']}")
    assert public.status_code == 200


def test_cancel_schedule_returns_to_approved(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    token = tokens["admin"]
    article = _create_article(client, token, str(approved_blog_item.id))
    client.post(f"/api/v1/blog/studio/articles/{article['id']}/submit", json={"actor": "e"}, headers=_headers(token))
    client.post(f"/api/v1/blog/studio/articles/{article['id']}/approve", json={"actor": "r"}, headers=_headers(token))
    client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(), "actor": "e"},
        headers=_headers(token),
    )
    cancelled = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/cancel-schedule",
        json={"actor": "e"},
        headers=_headers(token),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "approved"
    assert cancelled.json()["scheduled_at"] is None


def test_invalid_transition_is_rejected(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    article = _create_article(client, tokens["admin"], str(approved_blog_item.id))
    # draft → approved is not a valid jump; submit must come first.
    response = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/approve",
        json={"actor": "r"},
        headers=_headers(tokens["admin"]),
    )
    assert response.status_code == 422


def test_unpublish_returns_to_draft_and_hides_public(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    token = tokens["admin"]
    article = _create_article(client, token, str(approved_blog_item.id))
    _publish(client, token, article["id"])
    assert client.get(f"/api/v1/public/blog/{article['slug']}").status_code == 200

    unpublished = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/unpublish",
        json={"actor": "r"},
        headers=_headers(token),
    )
    assert unpublished.status_code == 200
    assert unpublished.json()["status"] == "draft"
    assert client.get(f"/api/v1/public/blog/{article['slug']}").status_code == 404


# ------------------------------------------------------- creation constraints


def test_only_approved_blog_items_become_articles(rbac_client, generated_content_item) -> None:
    client, tokens, _ = rbac_client
    # generated_content_item is a telegram item → wrong channel.
    wrong_channel = client.post(
        "/api/v1/blog/studio/articles",
        json={"content_item_id": str(generated_content_item.id), "actor": "e"},
        headers=_headers(tokens["admin"]),
    )
    assert wrong_channel.status_code == 422
    assert "blog" in wrong_channel.json()["error"]["message"].lower()


def test_one_article_per_content_item(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    _create_article(client, tokens["admin"], str(approved_blog_item.id))
    duplicate = client.post(
        "/api/v1/blog/studio/articles",
        json={"content_item_id": str(approved_blog_item.id), "actor": "e"},
        headers=_headers(tokens["admin"]),
    )
    assert duplicate.status_code == 422


def _same_cycle_topic(approved_blog_item):
    """Pick another topic of the same cycle in a fresh session."""
    from app.db.session import SessionLocal
    from app.models.discovery import Topic

    session = SessionLocal()
    topic = session.scalars(
        select(Topic).where(
            Topic.discovery_cycle_id == approved_blog_item.discovery_cycle_id,
            Topic.id != approved_blog_item.topic_id,
        )
    ).first()
    assert topic is not None
    return SimpleNamespace(session=session, topic=topic, cycle_id=approved_blog_item.discovery_cycle_id)


def test_slug_uniqueness_and_normalization(rbac_client, approved_blog_item, seeded) -> None:
    client, tokens, _ = rbac_client
    first = _create_article(client, tokens["admin"], str(approved_blog_item.id))

    # A second approved blog item whose title produces the same base slug.
    context = _same_cycle_topic(approved_blog_item)
    item = _make_approved_blog_item(context.session, context.topic, context.cycle_id)
    item.title = approved_blog_item.title  # same title → same base slug
    context.session.add(item)
    context.session.commit()

    second = _create_article(client, tokens["admin"], str(item.id))
    assert second["slug"] != first["slug"]
    assert second["slug"].startswith(first["slug"].rstrip("0123456789-") or first["slug"])

    explicit = client.patch(
        f"/api/v1/blog/studio/articles/{second['id']}",
        json={"slug": "In valid  Slug!!", "actor": "e"},
        headers=_headers(tokens["admin"]),
    )
    assert explicit.status_code == 200
    assert explicit.json()["slug"] == "in-valid-slug"


def test_edit_published_article_is_blocked(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    token = tokens["admin"]
    article = _create_article(client, token, str(approved_blog_item.id))
    _publish(client, token, article["id"])

    blocked = client.patch(
        f"/api/v1/blog/studio/articles/{article['id']}",
        json={"title": "عنوان جدید", "actor": "e"},
        headers=_headers(token),
    )
    assert blocked.status_code == 422


# --------------------------------------------------------------- sanitization


def test_body_html_is_sanitized(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    dangerous = (
        "# عنوان\n\nسلام <script>alert('xss')</script> دنیا\n\n"
        "[لینک](javascript:alert(1))\n\n<img src=x onerror=alert(2)>"
    )
    article = _create_article(client, tokens["admin"], str(approved_blog_item.id), body_markdown=dangerous)

    from lxml import html as lxml_html

    tree = lxml_html.fragment_fromstring(f"<div>{article['body_html']}</div>", create_parent="div")
    # No live script/iframe and no event-handler attributes anywhere.
    assert tree.xpath("//script") == []
    assert tree.xpath("//iframe") == []
    assert not any(attr.lower().startswith("on") for element in tree.iter() for attr in element.attrib)
    # javascript: URLs are stripped; the link survives as plain text.
    assert not any("javascript" in (element.attrib.get("href") or "").lower() for element in tree.iter("a"))
    # The visible prose is preserved.
    assert "سلام" in article["body_html"]


# ------------------------------------------------------------ public surface


def test_public_index_search_and_category(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    token = tokens["admin"]
    article = _create_article(client, token, str(approved_blog_item.id))
    _publish(client, token, article["id"])

    index = client.get("/api/v1/public/blog")
    assert index.status_code == 200
    assert [item["slug"] for item in index.json()] == [article["slug"]]

    search = client.get("/api/v1/public/blog", params={"q": article["title"][:10]})
    assert search.status_code == 200
    assert len(search.json()) == 1

    wrong_category = client.get("/api/v1/public/blog", params={"category": "academic"})
    assert wrong_category.status_code == 200
    assert wrong_category.json() == []

    related = client.get(f"/api/v1/public/blog/{article['slug']}/related")
    assert related.status_code == 200
    assert related.json() == []


def test_public_endpoints_need_no_token_when_auth_enabled(rbac_client, approved_blog_item) -> None:
    client, _tokens, _ = rbac_client
    assert client.get("/api/v1/public/blog").status_code == 200
    # Studio endpoints, in contrast, stay closed.
    assert client.get("/api/v1/blog/studio/articles").status_code == 401


def test_studio_reads_are_category_scoped(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    article = _create_article(client, tokens["admin"], str(approved_blog_item.id))

    ai_view = client.get("/api/v1/blog/studio/articles", headers=_headers(tokens["ai"]))
    assert ai_view.status_code == 200
    assert [row["id"] for row in ai_view.json()] == [article["id"]]

    academic_view = client.get("/api/v1/blog/studio/articles", headers=_headers(tokens["academic"]))
    assert academic_view.status_code == 200
    assert academic_view.json() == []

    foreign_detail = client.get(
        f"/api/v1/blog/studio/articles/{article['id']}", headers=_headers(tokens["academic"])
    )
    assert foreign_detail.status_code == 403

    foreign_publish = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/publish",
        json={"actor": "x"},
        headers=_headers(tokens["academic"]),
    )
    assert foreign_publish.status_code == 403


def test_candidates_only_include_unconverted_approved_blog_items(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client

    # A second approved blog item that has no article yet.
    context = _same_cycle_topic(approved_blog_item)
    try:
        item = _make_approved_blog_item(context.session, context.topic, context.cycle_id)
        item_id = str(item.id)
    finally:
        context.session.close()

    candidates = client.get("/api/v1/blog/studio/candidates", headers=_headers(tokens["admin"]))
    assert candidates.status_code == 200
    ids = {row["id"] for row in candidates.json()}
    assert item_id in ids, "approved blog items without an article are candidates"
    assert str(approved_blog_item.id) in ids

    _create_article(client, tokens["admin"], item_id)

    after = client.get("/api/v1/blog/studio/candidates", headers=_headers(tokens["admin"]))
    assert item_id not in {row["id"] for row in after.json()}

    # Scoped managers only see candidates of their own category.
    ai_view = client.get("/api/v1/blog/studio/candidates", headers=_headers(tokens["ai"]))
    assert ai_view.status_code == 200
    assert all(row["category_slug"] == "ai" for row in ai_view.json())


def test_public_categories_only_count_published_articles(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    article = _create_article(client, tokens["admin"], str(approved_blog_item.id))

    before = client.get("/api/v1/public/blog/categories")
    assert before.status_code == 200
    assert before.json() == [], "a draft article must not advertise its category"

    _publish(client, tokens["admin"], article["id"])

    after = client.get("/api/v1/public/blog/categories")
    assert after.status_code == 200
    assert [row["slug"] for row in after.json()] == [article["category_slug"]]
    assert after.json()[0]["count"] == 1


# ---------------------------------------------------------------- cover image


def test_public_cover_only_while_published(rbac_client, approved_blog_item) -> None:
    """A cover image is served publicly only through a PUBLISHED article."""
    from app.providers.images.base import ImageGenerationRequest
    from app.providers.images.mock import MockImageProvider

    client, tokens, _ = rbac_client
    token = tokens["admin"]
    item_id = str(approved_blog_item.id)

    article = _create_article(client, token, item_id)

    brief = client.post(
        f"/api/v1/content-items/{item_id}/visual-brief",
        json={"actor": "e"},
        headers=_headers(token),
    )
    assert brief.status_code == 201, brief.text
    png = MockImageProvider().generate(
        ImageGenerationRequest(prompt="cover", aspect_ratio="1:1")
    ).image_bytes
    upload = client.post(
        f"/api/v1/visual-briefs/{brief.json()['id']}/upload",
        files={"file": ("cover.png", png, "image/png")},
        data={"actor": "e"},
        headers=_headers(token),
    )
    assert upload.status_code == 201, upload.text
    asset_id = upload.json()["id"]

    patched = client.patch(
        f"/api/v1/blog/studio/articles/{article['id']}",
        json={"actor": "e", "cover_asset_id": asset_id},
        headers=_headers(token),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["cover_asset_id"] == asset_id

    # Draft: no public article and no public cover.
    assert client.get(f"/api/v1/public/blog/{article['slug']}").status_code == 404
    assert client.get(f"/api/v1/public/blog/{article['slug']}/cover").status_code == 404

    published = _publish(client, token, article["id"])
    assert published["published_at"] is not None

    public = client.get(f"/api/v1/public/blog/{article['slug']}")
    assert public.status_code == 200
    cover_url = public.json()["cover_url"]
    assert cover_url == f"/api/v1/public/blog/{article['slug']}/cover"

    cover = client.get(cover_url)
    assert cover.status_code == 200
    assert cover.headers["content-type"].startswith("image/png")
    assert cover.headers["x-content-type-options"] == "nosniff"
    assert cover.content == png

    # Unpublishing hides both the article and its cover immediately.
    unpublished = client.post(
        f"/api/v1/blog/studio/articles/{article['id']}/unpublish",
        json={"actor": "e"},
        headers=_headers(token),
    )
    assert unpublished.status_code == 200, unpublished.text
    assert client.get(f"/api/v1/public/blog/{article['slug']}").status_code == 404
    assert client.get(f"/api/v1/public/blog/{article['slug']}/cover").status_code == 404


def test_article_without_cover_reports_no_cover_url(rbac_client, approved_blog_item) -> None:
    client, tokens, _ = rbac_client
    token = tokens["admin"]
    article = _create_article(client, token, str(approved_blog_item.id))
    _publish(client, token, article["id"])
    public = client.get(f"/api/v1/public/blog/{article['slug']}")
    assert public.status_code == 200
    assert public.json()["cover_url"] is None
    assert client.get(f"/api/v1/public/blog/{article['slug']}/cover").status_code == 404
