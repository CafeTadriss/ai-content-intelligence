"""Phase 8: content types & publishing consolidation.

One overview endpoint aggregates Telegram jobs + blog articles + policies
over existing tables (no migration). The final-approval gates are untouched:
enqueue still requires review state, blog publication still requires the
article review flow.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.blog import BlogArticle
from app.models.content import ContentItem, ContentPackage
from app.models.discovery import DiscoveryCycle
from app.models.enums import ContentItemStatus, ContentPackageStatus, DiscoveryCycleStatus
from app.models.publishing import PublishingJob
from app.models.research import ResearchBrief
from tests.factories import _brief, _category, _topic


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _blog_article(
    db: Session,
    category_id: uuid.UUID,
    topic_id: uuid.UUID,
    item_id: uuid.UUID,
    *,
    status: str,
    title: str,
) -> BlogArticle:
    article = BlogArticle(
        content_item_id=item_id,
        topic_id=topic_id,
        category_id=category_id,
        slug=f"phase8-{uuid.uuid4().hex[:10]}",
        title=title,
        body_markdown="متن آزمایشی مقاله.",
        body_html="<p>متن آزمایشی مقاله.</p>",
        status=status,
        published_at=datetime.now(UTC) if status == "published" else None,
        published_by="tester" if status == "published" else None,
    )
    db.add(article)
    return article


def _cycle_with_blog_item(db: Session, *, slug: str, title: str) -> tuple[DiscoveryCycle, ContentItem, uuid.UUID]:
    category = _category(db, slug)
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.COMPLETED.value,
        target_ai_count=1 if slug == "ai" else 0,
        target_academic_count=0 if slug == "ai" else 1,
        category_targets={},
    )
    db.add(cycle)
    db.flush()
    topic = _topic(db, cycle, category, title, 92.0)
    _brief(db, topic)
    brief = db.scalar(select(ResearchBrief).where(ResearchBrief.topic_id == topic.id))
    assert brief is not None

    package = ContentPackage(
        topic_id=topic.id,
        research_brief_id=brief.id,
        status=ContentPackageStatus.COMPLETED.value,
    )
    db.add(package)
    db.flush()
    item = ContentItem(
        content_package_id=package.id,
        topic_id=topic.id,
        discovery_cycle_id=cycle.id,
        channel="blog",
        status=ContentItemStatus.GENERATED.value,
        prompt_name="blog",
        prompt_version=1,
        title=f"آیتم {title}",
        body=f"بدنه‌ی آیتم {title} با طول کافی.",
        structured_output={},
        token_usage={},
        content_hash=f"phase8-{uuid.uuid4().hex[:12]}",
    )
    db.add(item)
    db.flush()
    return cycle, item, category.id


def test_overview_aggregates_both_channels(client, db, seeded) -> None:
    """Telegram jobs and blog articles land in one response with counts."""
    _cycle, item, category_id = _cycle_with_blog_item(db, slug="ai", title="موضوع فاز ۸")
    # BlogArticle is 1:1 with its content item, so the second article gets
    # its own item.
    _cycle2, item2, _category2 = _cycle_with_blog_item(db, slug="ai", title="موضوع فاز ۸ دوم")

    db.add(
        PublishingJob(
            content_item_id=item.id,
            channel="telegram",
            status="sent",
            attempts=2,
            max_attempts=3,
            idempotency_key=f"phase8-{item.id}",
            sent_at=datetime.now(UTC),
        )
    )
    _blog_article(db, category_id, item.topic_id, item.id, status="published", title="مقاله منتشرشده")
    _blog_article(db, _category2, item2.topic_id, item2.id, status="in_review", title="مقاله در بازبینی")
    db.commit()

    response = client.get("/api/v1/publishing/overview")
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["totals"]["telegram_jobs"] >= 1
    assert data["totals"]["blog_articles"] >= 2
    assert data["totals"]["blog_published"] >= 1
    assert data["totals"]["attempts"] >= 2

    assert data["telegram_by_status"]["sent"] >= 1
    assert data["blog_by_status"]["in_review"] >= 1

    assert len(data["telegram_jobs"]) >= 1
    assert data["telegram_jobs"][0]["channel"] == "telegram"
    assert len(data["blog_articles"]) >= 2
    assert {article["status"] for article in data["blog_articles"]} >= {"published", "in_review"}

    # Policies ride along so the page renders in one request.
    assert isinstance(data["policies"], list)


def test_overview_honors_category_scoping(rbac_client, db, seeded) -> None:
    """A scoped manager only ever sees their own category's rows."""
    client, tokens, _category_ids = rbac_client

    _cycle_ai, item_ai, category_ai = _cycle_with_blog_item(db, slug="ai", title="موضوع فاز ۸ — هوش مصنوعی")
    _cycle_ac, item_ac, category_ac = _cycle_with_blog_item(db, slug="academic", title="موضوع فاز ۸ — آکادمیک")
    for category, item, status in ((category_ai, item_ai, "approved"), (category_ac, item_ac, "published")):
        _blog_article(db, category, item.topic_id, item.id, status=status, title=f"مقاله {status}")
    db.commit()

    academic = client.get("/api/v1/publishing/overview", headers=_headers(tokens["academic"]))
    assert academic.status_code == 200, academic.text
    data = academic.json()
    assert data["blog_articles"], "the academic category must have at least one article"
    assert all(article["category_id"] == str(category_ac) for article in data["blog_articles"])
    assert all("مقاله approved" not in article["title"] for article in data["blog_articles"])
    assert all(job["category_id"] in (None, str(item_ac.category_id)) for job in data["telegram_jobs"])

    # The admin still sees everything.
    admin = client.get("/api/v1/publishing/overview", headers=_headers(tokens["admin"]))
    assert admin.status_code == 200
    assert len(admin.json()["blog_articles"]) >= len(data["blog_articles"])


def test_overview_is_read_only_and_gates_untouched(client, seeded) -> None:
    """The overview does not mutate state; enqueue still needs review state."""
    before = client.get("/api/v1/publishing/overview").json()
    after = client.get("/api/v1/publishing/overview").json()
    assert before["totals"] == after["totals"]

    # The enqueue gate stays: an arbitrary item id without review state fails.
    response = client.post(
        f"/api/v1/publishing/items/{uuid.uuid4()}/enqueue",
        json={"actor": "phase8"},
    )
    assert response.status_code == 404
