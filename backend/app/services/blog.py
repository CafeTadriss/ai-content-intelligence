"""Blog article service: lifecycle, slugs, sanitization and public reads.

Lifecycle (explicit, validated here — never inferred from flags):

    DRAFT → IN_REVIEW → APPROVED → SCHEDULED → PUBLISHED

Editorial policy (decision D7): external publication requires final approval.
An article cannot be scheduled or published while it is not ``APPROVED``, and
only ``PUBLISHED`` articles are returned by the public read endpoints.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import BusinessRuleError, NotFoundError
from app.models.blog import BlogArticle
from app.models.content import ContentItem
from app.models.enums import ContentChannel, ContentItemStatus
from app.repositories.intelligence import AuditRepository
from app.services.sanitizer import render_article_html

ARTICLE_STATUSES = ("draft", "in_review", "approved", "scheduled", "published")

_SLUG_FORBIDDEN = re.compile(r"[^\w\u0600-\u06FF\s-]", re.UNICODE)
_SLUG_MULTI_DASH = re.compile(r"-{2,}")

# Slugs that would collide with public routes (``/public/blog/categories``).
_RESERVED_SLUGS = {"categories", "related", "public"}

# Allowed transitions: from → {to, ...}
_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"in_review"},
    "in_review": {"approved", "draft"},  # review may reject back to draft
    "approved": {"scheduled", "published"},
    "scheduled": {"published", "approved"},  # cancel_schedule returns to approved
    "published": {"draft"},  # unpublish for corrections
}


class BlogService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditRepository(db)

    # ------------------------------------------------------------ creation

    def create_from_content_item(
        self,
        content_item_id: uuid.UUID,
        *,
        actor: str,
        slug: str | None = None,
        title: str | None = None,
        excerpt: str | None = None,
        meta_description: str | None = None,
        body_markdown: str | None = None,
        cover_asset_id: uuid.UUID | None = None,
    ) -> BlogArticle:
        item = self.db.get(ContentItem, content_item_id)
        if item is None:
            raise NotFoundError("Content item not found")
        if item.channel != ContentChannel.BLOG.value:
            raise BusinessRuleError(
                "Only blog-channel content items can become blog articles.",
                details={"channel": item.channel},
            )
        if item.status != ContentItemStatus.APPROVED.value:
            # D7: the article pipeline starts from approved content only.
            raise BusinessRuleError(
                "Only approved content items can become blog articles.",
                details={"status": item.status},
            )
        existing = self.db.scalar(select(BlogArticle).where(BlogArticle.content_item_id == item.id))
        if existing is not None:
            raise BusinessRuleError(
                "A blog article already exists for this content item.",
                details={"article_id": str(existing.id), "slug": existing.slug},
            )

        title = (title or item.title or "").strip() or "مقاله بدون عنوان"
        markdown = (body_markdown if body_markdown is not None and body_markdown.strip() else item.body) or ""
        meta = meta_description or self._meta_from_structured_output(item)

        article = BlogArticle(
            content_item_id=item.id,
            topic_id=item.topic_id,
            category_id=item.topic.category_id if item.topic else _category_id_of(item),
            slug=self._unique_slug(slug or title),
            title=title[:300],
            excerpt=(excerpt or "").strip()[:500] or None,
            body_markdown=markdown,
            body_html=render_article_html(markdown),
            meta_description=(meta or "").strip()[:200] or None,
            status="draft",
            cover_asset_id=cover_asset_id,
            created_by=actor,
        )
        self.db.add(article)
        self.db.flush()
        self.audit.add(
            event_type="blog_article_created",
            entity_type="blog_article",
            entity_id=article.id,
            actor=actor,
            details={"slug": article.slug, "content_item_id": str(item.id)},
        )
        self.db.commit()
        return article

    # ------------------------------------------------------------- editing

    def update_article(
        self,
        article_id: uuid.UUID,
        *,
        actor: str,
        title: str | None = None,
        slug: str | None = None,
        excerpt: str | None = None,
        meta_description: str | None = None,
        body_markdown: str | None = None,
        cover_asset_id: uuid.UUID | None = ...,
    ) -> BlogArticle:
        article = self.get_article(article_id)
        if article.status == "published":
            raise BusinessRuleError(
                "Published articles cannot be edited directly; unpublish them first.",
                details={"status": article.status},
            )
        if title is not None:
            cleaned = title.strip()
            if not cleaned:
                raise BusinessRuleError("Title cannot be empty.")
            article.title = cleaned[:300]
        if slug is not None:
            normalized = self._normalize_slug(slug)
            if not normalized:
                raise BusinessRuleError("Slug cannot be empty.")
            if normalized != article.slug and self._slug_taken(normalized, article.id):
                raise BusinessRuleError("This slug is already in use.", details={"slug": normalized})
            article.slug = normalized
        if excerpt is not None:
            article.excerpt = excerpt.strip()[:500] or None
        if meta_description is not None:
            article.meta_description = meta_description.strip()[:200] or None
        if body_markdown is not None:
            if not body_markdown.strip():
                raise BusinessRuleError("Article body cannot be empty.")
            article.body_markdown = body_markdown
            # Every body change is re-sanitized before persistence.
            article.body_html = render_article_html(body_markdown)
        if cover_asset_id is not ...:
            article.cover_asset_id = cover_asset_id
        article.updated_at = datetime.now(UTC)
        self.audit.add(
            event_type="blog_article_updated",
            entity_type="blog_article",
            entity_id=article.id,
            actor=actor,
            details={"status": article.status},
        )
        self.db.commit()
        return article

    # ----------------------------------------------------------- lifecycle

    def submit_for_review(self, article_id: uuid.UUID, *, actor: str) -> BlogArticle:
        return self._transition(article_id, "in_review", actor, event="blog_article_submitted")

    def approve(self, article_id: uuid.UUID, *, actor: str) -> BlogArticle:
        return self._transition(article_id, "approved", actor, event="blog_article_approved")

    def reject(self, article_id: uuid.UUID, *, actor: str, note: str | None = None) -> BlogArticle:
        article = self._transition(article_id, "draft", actor, event="blog_article_rejected")
        if note:
            self.audit.add(
                event_type="blog_article_rejection_note",
                entity_type="blog_article",
                entity_id=article.id,
                actor=actor,
                details={"note": note[:2000]},
            )
            self.db.commit()
        return article

    def schedule(self, article_id: uuid.UUID, *, actor: str, when: datetime) -> BlogArticle:
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        if when <= datetime.now(UTC):
            raise BusinessRuleError("The schedule time must be in the future.")
        article = self._transition(article_id, "scheduled", actor)
        article.scheduled_at = when
        self.audit.add(
            event_type="blog_article_scheduled",
            entity_type="blog_article",
            entity_id=article.id,
            actor=actor,
            details={"scheduled_at": when.isoformat()},
        )
        self.db.commit()
        return article

    def cancel_schedule(self, article_id: uuid.UUID, *, actor: str) -> BlogArticle:
        article = self._transition(article_id, "approved", actor)
        article.scheduled_at = None
        self.audit.add(
            event_type="blog_article_schedule_cancelled",
            entity_type="blog_article",
            entity_id=article.id,
            actor=actor,
        )
        self.db.commit()
        return article

    def publish(self, article_id: uuid.UUID, *, actor: str) -> BlogArticle:
        article = self._transition(article_id, "published", actor)
        article.published_at = datetime.now(UTC)
        article.published_by = actor
        self.audit.add(
            event_type="blog_article_published",
            entity_type="blog_article",
            entity_id=article.id,
            actor=actor,
            details={"slug": article.slug},
        )
        self.db.commit()
        return article

    def unpublish(self, article_id: uuid.UUID, *, actor: str) -> BlogArticle:
        article = self._transition(article_id, "draft", actor)
        article.published_at = None
        article.published_by = None
        article.scheduled_at = None
        self.audit.add(
            event_type="blog_article_unpublished",
            entity_type="blog_article",
            entity_id=article.id,
            actor=actor,
        )
        self.db.commit()
        return article

    def publish_due(self, *, actor: str = "scheduler") -> list[str]:
        """Publish every scheduled article whose time has arrived.

        Called by the worker tick (or manually). Articles already published are
        never touched again — the query only sees ``scheduled`` rows.
        """
        now = datetime.now(UTC)
        due = list(
            self.db.scalars(
                select(BlogArticle).where(BlogArticle.status == "scheduled", BlogArticle.scheduled_at <= now)
            )
        )
        published: list[str] = []
        for article in due:
            article.status = "published"
            article.published_at = datetime.now(UTC)
            article.published_by = actor
            self.audit.add(
                event_type="blog_article_published",
                entity_type="blog_article",
                entity_id=article.id,
                actor=actor,
                details={"slug": article.slug, "scheduled": True},
            )
            published.append(str(article.id))
        if published:
            self.db.commit()
        return published

    def candidates(self, *, category_ids: list[uuid.UUID] | None = None, limit: int = 50) -> list[ContentItem]:
        """Approved blog-channel items that do not have an article yet."""
        from app.models.discovery import Topic

        stmt = (
            select(ContentItem)
            .join(Topic, Topic.id == ContentItem.topic_id)
            .outerjoin(BlogArticle, BlogArticle.content_item_id == ContentItem.id)
            .where(
                ContentItem.channel == ContentChannel.BLOG.value,
                ContentItem.status == ContentItemStatus.APPROVED.value,
                BlogArticle.id.is_(None),
            )
            .options(selectinload(ContentItem.topic).selectinload(Topic.category))
            .order_by(ContentItem.updated_at.desc())
            .limit(limit)
        )
        if category_ids is not None:
            stmt = stmt.where(Topic.category_id.in_(category_ids))
        return list(self.db.scalars(stmt))

    # --------------------------------------------------------------- reads

    def get_article(self, article_id: uuid.UUID) -> BlogArticle:
        article = self.db.get(
            BlogArticle,
            article_id,
            options=(selectinload(BlogArticle.category), selectinload(BlogArticle.topic)),
        )
        if article is None:
            raise NotFoundError("Blog article not found")
        return article

    def get_by_slug(self, slug: str) -> BlogArticle | None:
        return self.db.scalar(
            select(BlogArticle)
            .where(BlogArticle.slug == slug)
            .options(selectinload(BlogArticle.category), selectinload(BlogArticle.topic))
        )

    def list_articles(
        self,
        *,
        status: str | None = None,
        category_id: uuid.UUID | None = None,
        category_ids: list[uuid.UUID] | None = None,
        q: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[BlogArticle], int]:
        filters = []
        if status is not None:
            filters.append(BlogArticle.status == status)
        if category_id is not None:
            filters.append(BlogArticle.category_id == category_id)
        if category_ids is not None:
            filters.append(BlogArticle.category_id.in_(category_ids))
        if q:
            pattern = f"%{q.strip()}%"
            filters.append(or_(BlogArticle.title.ilike(pattern), BlogArticle.body_markdown.ilike(pattern)))
        total = int(self.db.scalar(select(func.count()).select_from(BlogArticle).where(*filters)) or 0)
        stmt = (
            select(BlogArticle)
            .where(*filters)
            .options(selectinload(BlogArticle.category))
            .order_by(BlogArticle.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self.db.scalars(stmt)), total

    # --------------------------------------------------------- public reads

    def list_public(
        self,
        *,
        q: str | None = None,
        category_slug: str | None = None,
        limit: int = 12,
        offset: int = 0,
    ) -> tuple[list[BlogArticle], int]:
        """Published articles only — the draft-never-public guarantee."""
        filters = [BlogArticle.status == "published"]
        if q:
            pattern = f"%{q.strip()}%"
            filters.append(or_(BlogArticle.title.ilike(pattern), BlogArticle.body_markdown.ilike(pattern)))
        if category_slug:
            filters.append(BlogArticle.category.has(slug=category_slug))
        total = int(self.db.scalar(select(func.count()).select_from(BlogArticle).where(*filters)) or 0)
        stmt = (
            select(BlogArticle)
            .where(*filters)
            .options(selectinload(BlogArticle.category))
            .order_by(BlogArticle.published_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self.db.scalars(stmt)), total

    def get_public_by_slug(self, slug: str) -> BlogArticle | None:
        """A single published article; drafts/scheduled return ``None`` (404)."""
        return self.db.scalar(
            select(BlogArticle)
            .where(BlogArticle.slug == slug, BlogArticle.status == "published")
            .options(selectinload(BlogArticle.category), selectinload(BlogArticle.topic))
        )

    def public_categories(self) -> list[tuple[str, str, int]]:
        """Categories that currently have at least one published article."""
        from app.models.catalog import Category

        rows = self.db.execute(
            select(Category.slug, Category.name, func.count(BlogArticle.id))
            .join(BlogArticle, BlogArticle.category_id == Category.id)
            .where(BlogArticle.status == "published")
            .group_by(Category.slug, Category.name)
            .order_by(Category.name)
        ).all()
        return [(slug, name, int(count)) for slug, name, count in rows]

    def related_public(self, article: BlogArticle, *, limit: int = 4) -> list[BlogArticle]:
        stmt = (
            select(BlogArticle)
            .where(
                BlogArticle.status == "published",
                BlogArticle.category_id == article.category_id,
                BlogArticle.id != article.id,
            )
            .options(selectinload(BlogArticle.category))
            .order_by(BlogArticle.published_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt))

    # ------------------------------------------------------------- helpers

    def _transition(
        self, article_id: uuid.UUID, to_status: str, actor: str, *, event: str | None = None
    ) -> BlogArticle:
        article = self.get_article(article_id)
        allowed = _TRANSITIONS.get(article.status, set())
        if to_status not in allowed:
            raise BusinessRuleError(
                "This lifecycle transition is not allowed.",
                details={"from": article.status, "to": to_status, "allowed": sorted(allowed)},
            )
        article.status = to_status
        article.updated_at = datetime.now(UTC)
        self.audit.add(
            event_type=event or "blog_article_transitioned",
            entity_type="blog_article",
            entity_id=article.id,
            actor=actor,
            details={"to": to_status},
        )
        # Commit before returning: the request session closes after the
        # response, so anything left uncommitted would silently roll back.
        self.db.commit()
        return article

    def _unique_slug(self, raw: str) -> str:
        base = self._normalize_slug(raw) or "article"
        if base in _RESERVED_SLUGS:
            base = f"{base}-article"
        candidate = base
        counter = 2
        while self._slug_taken(candidate, None):
            candidate = f"{base}-{counter}"
            counter += 1
        return candidate

    def _slug_taken(self, slug: str, exclude_id: uuid.UUID | None) -> bool:
        stmt = select(BlogArticle.id).where(BlogArticle.slug == slug)
        if exclude_id is not None:
            stmt = stmt.where(BlogArticle.id != exclude_id)
        return self.db.scalar(stmt) is not None

    @staticmethod
    def _normalize_slug(raw: str) -> str:
        value = (raw or "").strip().lower()
        value = _SLUG_FORBIDDEN.sub(" ", value)
        value = re.sub(r"\s+", "-", value.strip())
        return _SLUG_MULTI_DASH.sub("-", value).strip("-")[:255]

    @staticmethod
    def _meta_from_structured_output(item: ContentItem) -> str | None:
        seo: dict[str, Any] = (item.structured_output or {}).get("seo") or {}
        description = seo.get("meta_description")
        return str(description).strip()[:200] if description else None


def _category_id_of(item: ContentItem) -> uuid.UUID:
    topic = item.topic
    if topic is None or topic.category_id is None:
        raise BusinessRuleError("The content item has no topic/category to attach the article to.")
    return topic.category_id


__all__ = ["ARTICLE_STATUSES", "BlogService"]
