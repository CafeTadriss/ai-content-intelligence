"""Publishing overview (Phase 8: one surface over Telegram + Blog).

A read model over existing tables — no new writes and no migration. It
aggregates Telegram jobs, blog articles, per-category policies and attempt
totals so the publishing page can list both channels in one place while the
final-approval gates (item review for Telegram, article review for the blog)
stay exactly as they are.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.blog import BlogArticle
from app.models.content import ContentItem
from app.models.discovery import Topic
from app.models.publishing import PublishingJob
from app.services.blog import ARTICLE_STATUSES
from app.services.telegram_publishing import CHANNEL

# Documented job statuses (models/publishing.py): a job is "open" while it can
# still be sent; sent/failed/cancelled are terminal.
JOB_STATUSES = ("pending", "scheduled", "running", "sent", "failed", "cancelled")
OPEN_JOB_STATUSES = ("pending", "scheduled", "running")


class PublishingOverviewService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def overview(
        self,
        *,
        category_ids: list[uuid.UUID] | None = None,
        job_limit: int = 25,
        article_limit: int = 25,
    ) -> dict[str, Any]:
        telegram_status = self._telegram_status_counts(category_ids)
        blog_status = self._blog_status_counts(category_ids)

        telegram_jobs = self._latest_jobs(category_ids, limit=job_limit)
        blog_articles = self._latest_articles(category_ids, limit=article_limit)
        manual_jobs = self._latest_jobs(category_ids, limit=job_limit, exclude_channel=CHANNEL)
        channel_counts = self._channel_status_counts(category_ids)

        totals = {
            "telegram_jobs": sum(telegram_status.values()),
            "blog_articles": sum(blog_status.values()),
            "telegram_open": sum(telegram_status.get(status, 0) for status in OPEN_JOB_STATUSES),
            "telegram_sent": telegram_status.get("sent", 0),
            "telegram_failed": telegram_status.get("failed", 0),
            "blog_published": blog_status.get("published", 0),
            "blog_open": sum(
                blog_status.get(status, 0) for status in ARTICLE_STATUSES if status != "published"
            ),
            "attempts": self._attempt_total(category_ids),
        }

        return {
            "totals": totals,
            "telegram_by_status": {status: telegram_status.get(status, 0) for status in JOB_STATUSES},
            "blog_by_status": {status: blog_status.get(status, 0) for status in ARTICLE_STATUSES},
            "channels": {
                channel: {
                    "by_status": {status: values.get(status, 0) for status in JOB_STATUSES},
                    "total": sum(values.values()),
                }
                for channel, values in channel_counts.items()
            },
            "telegram_jobs": telegram_jobs,
            "manual_jobs": manual_jobs,
            "blog_articles": blog_articles,
        }

    # ------------------------------------------------------------ internals

    def _telegram_status_counts(self, category_ids: list[uuid.UUID] | None) -> dict[str, int]:
        stmt = (
            select(PublishingJob.status, func.count())
            .join(ContentItem, ContentItem.id == PublishingJob.content_item_id)
            .where(PublishingJob.channel == CHANNEL)
            .group_by(PublishingJob.status)
        )
        if category_ids is not None:
            stmt = stmt.join(Topic, Topic.id == ContentItem.topic_id).where(Topic.category_id.in_(category_ids))
        return {status: int(count) for status, count in self.db.execute(stmt).all()}

    def _blog_status_counts(self, category_ids: list[uuid.UUID] | None) -> dict[str, int]:
        stmt = select(BlogArticle.status, func.count())
        if category_ids is not None:
            stmt = stmt.where(BlogArticle.category_id.in_(category_ids))
        stmt = stmt.group_by(BlogArticle.status)
        return {status: int(count) for status, count in self.db.execute(stmt).all()}

    def _latest_jobs(
        self,
        category_ids: list[uuid.UUID] | None,
        *,
        limit: int,
        exclude_channel: str | None = None,
    ) -> list[PublishingJob]:
        stmt = (
            select(PublishingJob)
            .join(ContentItem, ContentItem.id == PublishingJob.content_item_id)
            .order_by(PublishingJob.created_at.desc())
            .limit(limit)
        )
        if exclude_channel is None:
            stmt = stmt.where(PublishingJob.channel == CHANNEL)
        else:
            stmt = stmt.where(PublishingJob.channel != exclude_channel)
        if category_ids is not None:
            stmt = stmt.join(Topic, Topic.id == ContentItem.topic_id).where(Topic.category_id.in_(category_ids))
        return list(self.db.scalars(stmt))

    def _channel_status_counts(
        self, category_ids: list[uuid.UUID] | None
    ) -> dict[str, dict[str, int]]:
        stmt = select(PublishingJob.channel, PublishingJob.status, func.count()).group_by(
            PublishingJob.channel, PublishingJob.status
        )
        if category_ids is not None:
            stmt = (
                stmt.join(ContentItem, ContentItem.id == PublishingJob.content_item_id)
                .join(Topic, Topic.id == ContentItem.topic_id)
                .where(Topic.category_id.in_(category_ids))
            )
        result: dict[str, dict[str, int]] = {}
        for channel, status, count in self.db.execute(stmt).all():
            result.setdefault(channel, {})[status] = int(count)
        return result

    def _latest_articles(
        self, category_ids: list[uuid.UUID] | None, *, limit: int
    ) -> list[BlogArticle]:
        stmt = select(BlogArticle).order_by(BlogArticle.updated_at.desc()).limit(limit)
        if category_ids is not None:
            stmt = stmt.where(BlogArticle.category_id.in_(category_ids))
        return list(self.db.scalars(stmt))

    def _attempt_total(self, category_ids: list[uuid.UUID] | None) -> int:
        stmt = (
            select(func.coalesce(func.sum(PublishingJob.attempts), 0))
            .join(ContentItem, ContentItem.id == PublishingJob.content_item_id)
            .where(PublishingJob.channel == CHANNEL)
        )
        if category_ids is not None:
            stmt = stmt.join(Topic, Topic.id == ContentItem.topic_id).where(Topic.category_id.in_(category_ids))
        return int(self.db.scalar(stmt) or 0)


__all__ = ["PublishingOverviewService"]
