"""RSS feed registration lifecycle for automated discovery."""

from __future__ import annotations

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.models.sources import RssFeed
from app.repositories.catalog import CategoryRepository
from app.repositories.sources import RssFeedRepository
from app.schemas.source_discovery import RssFeedCreate, RssFeedUpdate
from app.shared.urls import normalize_url


class RssFeedService:
    """Owns validation, canonicalization and persistence of RSS feeds.

    Feed URLs are normalized before storage and duplicate checks so the same
    resource cannot be registered twice through tracking parameters, fragments
    or host/scheme casing.
    """

    def __init__(self, db: Session) -> None:
        self.db = db
        self.categories = CategoryRepository(db)
        self.feeds = RssFeedRepository(db)

    def list(
        self,
        category_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[RssFeed], int]:
        return self.feeds.list(category_id=category_id, limit=limit, offset=offset)

    def create(self, payload: RssFeedCreate) -> RssFeed:
        category = self.categories.get(payload.category_id)
        if category is None or not category.is_active:
            raise NotFoundError("Category not found or inactive")

        feed_url = normalize_url(payload.feed_url)
        if self.feeds.find(category_id=category.id, feed_url=feed_url) is not None:
            raise ConflictError("This feed is already registered for the category")

        feed = RssFeed(
            category_id=category.id,
            feed_url=feed_url,
            source_name=payload.source_name,
            enabled=payload.enabled,
            check_interval_minutes=payload.check_interval_minutes,
            max_items=payload.max_items,
        )
        try:
            self.feeds.add(feed)
            self.db.commit()
        except IntegrityError:
            # The unique constraint is the final arbiter under concurrency.
            self.db.rollback()
            raise ConflictError("This feed is already registered for the category") from None

        self.db.refresh(feed)
        return feed

    def update(self, feed_id: uuid.UUID, payload: RssFeedUpdate) -> RssFeed:
        feed = self.feeds.get(feed_id)
        if feed is None:
            raise NotFoundError("RSS feed not found")

        for field, value in payload.model_dump(exclude_unset=True).items():
            if value is not None:
                setattr(feed, field, value)

        self.db.commit()
        self.db.refresh(feed)
        return feed

    def delete(self, feed_id: uuid.UUID) -> None:
        feed = self.feeds.get(feed_id)
        if feed is None:
            raise NotFoundError("RSS feed not found")
        self.feeds.delete(feed)
        self.db.commit()


__all__ = ["RssFeedService"]
