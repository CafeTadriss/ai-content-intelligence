"""Blog endpoints: public reads (no auth) + editorial studio (auth + scope).

Public endpoints live under ``/public/blog`` and are excluded from the global
authentication gate: only ``PUBLISHED`` articles are ever returned there.
Studio endpoints live under ``/blog/studio``, are role-guarded and are
category-scoped like the rest of the API.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import (
    CategoryScope,
    assert_topic_allowed,
    get_category_scope,
    get_db,
    require_editor,
    require_reviewer,
)
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.models.blog import BlogArticle
from app.models.content import ContentItem
from app.models.intelligence import ImageAsset
from app.providers.storage.local import LocalFileStorage
from app.services.blog import BlogService
from app.services.publishing import PublishingService

router = APIRouter(tags=["blog"])


def _service(db: Annotated[Session, Depends(get_db)]) -> BlogService:
    return BlogService(db)


ServiceDep = Annotated[BlogService, Depends(_service)]

ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


class BlogArticlePublic(BaseModel):
    id: uuid.UUID
    slug: str
    title: str
    excerpt: str | None
    body_html: str
    meta_description: str | None
    category_slug: str
    category_name: str
    published_at: datetime | None
    updated_at: datetime
    # Relative API path when a cover exists; only for PUBLISHED articles.
    cover_url: str | None = None


class BlogCategoryPublic(BaseModel):
    slug: str
    name: str
    count: int


class BlogArticleAdmin(BaseModel):
    id: uuid.UUID
    content_item_id: uuid.UUID
    topic_id: uuid.UUID
    slug: str
    title: str
    excerpt: str | None
    body_markdown: str
    body_html: str
    meta_description: str | None
    status: str
    cover_asset_id: uuid.UUID | None
    scheduled_at: datetime | None
    published_at: datetime | None
    published_by: str | None
    category_id: uuid.UUID
    category_slug: str
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class BlogArticleCreate(BaseModel):
    content_item_id: uuid.UUID
    slug: str | None = Field(default=None, max_length=255)
    title: str | None = Field(default=None, max_length=300)
    excerpt: str | None = Field(default=None, max_length=500)
    meta_description: str | None = Field(default=None, max_length=200)
    body_markdown: str | None = None
    cover_asset_id: uuid.UUID | None = None
    actor: str = Field(default="editor", max_length=255)


class BlogArticleUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    slug: str | None = Field(default=None, max_length=255)
    excerpt: str | None = Field(default=None, max_length=500)
    meta_description: str | None = Field(default=None, max_length=200)
    body_markdown: str | None = None
    cover_asset_id: uuid.UUID | None = None
    actor: str = Field(default="editor", max_length=255)


class BlogCandidateRead(BaseModel):
    id: uuid.UUID
    title: str | None
    topic_title: str
    category_slug: str
    category_name: str
    updated_at: datetime


class ScheduleRequest(BaseModel):
    scheduled_at: datetime
    actor: str = Field(default="editor", max_length=255)


class ActorRequest(BaseModel):
    actor: str = Field(default="editor", max_length=255)


class RejectRequest(BaseModel):
    actor: str = Field(default="reviewer", max_length=255)
    note: str | None = Field(default=None, max_length=2000)


def _public_read(article: BlogArticle) -> BlogArticlePublic:
    return BlogArticlePublic(
        id=article.id,
        slug=article.slug,
        title=article.title,
        excerpt=article.excerpt,
        body_html=article.body_html,
        meta_description=article.meta_description,
        category_slug=article.category.slug if article.category else "",
        category_name=article.category.name if article.category else "",
        published_at=article.published_at,
        updated_at=article.updated_at,
        cover_url=f"/api/v1/public/blog/{article.slug}/cover" if article.cover_asset_id else None,
    )


def _admin_read(article: BlogArticle) -> BlogArticleAdmin:
    return BlogArticleAdmin(
        id=article.id,
        content_item_id=article.content_item_id,
        topic_id=article.topic_id,
        slug=article.slug,
        title=article.title,
        excerpt=article.excerpt,
        body_markdown=article.body_markdown,
        body_html=article.body_html,
        meta_description=article.meta_description,
        status=article.status,
        cover_asset_id=article.cover_asset_id,
        scheduled_at=article.scheduled_at,
        published_at=article.published_at,
        published_by=article.published_by,
        category_id=article.category_id,
        category_slug=article.category.slug if article.category else "",
        created_by=article.created_by,
        created_at=article.created_at,
        updated_at=article.updated_at,
    )


# ---------------------------------------------------------------- public


@router.get("/public/blog", response_model=list[BlogArticlePublic])
def public_blog_index(
    service: ServiceDep,
    q: str | None = Query(default=None, max_length=200),
    category: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=12, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> list[BlogArticlePublic]:
    articles, _total = service.list_public(q=q, category_slug=category, limit=limit, offset=offset)
    return [_public_read(article) for article in articles]


@router.get("/public/blog/categories", response_model=list[BlogCategoryPublic])
def public_blog_categories(service: ServiceDep) -> list[BlogCategoryPublic]:
    return [
        BlogCategoryPublic(slug=slug, name=name, count=count)
        for slug, name, count in service.public_categories()
    ]


@router.get("/public/blog/{slug}", response_model=BlogArticlePublic)
def public_article(slug: str, service: ServiceDep) -> BlogArticlePublic:
    article = service.get_public_by_slug(slug)
    if article is None:
        # Drafts, scheduled and unknown slugs are indistinguishable publicly.
        raise NotFoundError("Blog article not found")
    return _public_read(article)


@router.get("/public/blog/{slug}/cover")
def public_article_cover(slug: str, service: ServiceDep):
    """Serve a cover image only while its article is PUBLISHED.

    Unpublishing or deleting the article (or clearing its cover) makes this
    endpoint 404 immediately. Draft/scheduled assets are never reachable here.
    """
    from fastapi import Response

    article = service.get_public_by_slug(slug)
    if article is None or article.cover_asset_id is None:
        raise NotFoundError("Blog article cover not found")
    asset = service.db.get(ImageAsset, article.cover_asset_id)
    if asset is None or asset.status != "ready" or not asset.storage_path:
        raise NotFoundError("Blog article cover not found")
    storage = LocalFileStorage(get_settings().storage_root)
    try:
        data = storage.read(asset.storage_path)
    except (FileNotFoundError, ValueError):
        raise NotFoundError("Blog article cover not found") from None
    return Response(
        content=data,
        media_type=asset.content_type or "application/octet-stream",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=60",
            "Content-Disposition": f'inline; filename="{asset.id}"',
        },
    )


@router.get("/public/blog/{slug}/related", response_model=list[BlogArticlePublic])
def public_related_articles(slug: str, service: ServiceDep, limit: int = Query(default=4, ge=1, le=10)) -> list:
    article = service.get_public_by_slug(slug)
    if article is None:
        raise NotFoundError("Blog article not found")
    return [_public_read(item) for item in service.related_public(article, limit=limit)]


# ---------------------------------------------------------------- studio


@router.get("/blog/studio/articles", response_model=list[BlogArticleAdmin])
def list_studio_articles(
    service: ServiceDep,
    scope: ScopeDep,
    status: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[BlogArticleAdmin]:
    articles, _total = service.list_articles(
        status=status,
        category_ids=scope.allowed_ids if scope.is_scoped else None,
        q=q,
        limit=limit,
        offset=offset,
    )
    return [_admin_read(article) for article in articles]


@router.get("/blog/studio/candidates", response_model=list[BlogCandidateRead])
def list_studio_candidates(
    service: ServiceDep,
    scope: ScopeDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[BlogCandidateRead]:
    items = service.candidates(category_ids=scope.allowed_ids if scope.is_scoped else None, limit=limit)
    reads: list[BlogCandidateRead] = []
    for item in items:
        topic = item.topic
        reads.append(
            BlogCandidateRead(
                id=item.id,
                title=item.title,
                topic_title=topic.title if topic else "",
                category_slug=topic.category.slug if topic and topic.category else "",
                category_name=topic.category.name if topic and topic.category else "",
                updated_at=item.updated_at,
            )
        )
    return reads


@router.post("/blog/studio/articles", response_model=BlogArticleAdmin, status_code=201)
def create_studio_article(payload: BlogArticleCreate, service: ServiceDep, scope: ScopeDep) -> BlogArticleAdmin:
    item = service.db.get(ContentItem, payload.content_item_id)
    if item is not None:
        assert_topic_allowed(scope, service.db, item.topic_id)
    article = service.create_from_content_item(
        payload.content_item_id,
        actor=payload.actor,
        slug=payload.slug,
        title=payload.title,
        excerpt=payload.excerpt,
        meta_description=payload.meta_description,
        body_markdown=payload.body_markdown,
        cover_asset_id=payload.cover_asset_id,
    )
    return _admin_read(article)


@router.get("/blog/studio/articles/{article_id}", response_model=BlogArticleAdmin)
def get_studio_article(article_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> BlogArticleAdmin:
    article = service.get_article(article_id)
    assert_topic_allowed(scope, service.db, article.topic_id)
    return _admin_read(article)


@router.patch("/blog/studio/articles/{article_id}", response_model=BlogArticleAdmin)
def update_studio_article(
    article_id: uuid.UUID,
    payload: BlogArticleUpdate,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> BlogArticleAdmin:
    article = service.get_article(article_id)
    assert_topic_allowed(scope, service.db, article.topic_id)
    updated = service.update_article(
        article_id,
        actor=payload.actor,
        title=payload.title,
        slug=payload.slug,
        excerpt=payload.excerpt,
        meta_description=payload.meta_description,
        body_markdown=payload.body_markdown,
        # Only touch the cover when the field was explicitly sent.
        cover_asset_id=payload.cover_asset_id if "cover_asset_id" in payload.model_fields_set else ...,
    )
    return _admin_read(updated)


@router.post("/blog/studio/articles/{article_id}/submit", response_model=BlogArticleAdmin)
def submit_article(
    article_id: uuid.UUID,
    payload: ActorRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> BlogArticleAdmin:
    article = service.get_article(article_id)
    assert_topic_allowed(scope, service.db, article.topic_id)
    return _admin_read(service.submit_for_review(article_id, actor=payload.actor))


@router.post("/blog/studio/articles/{article_id}/approve", response_model=BlogArticleAdmin)
def approve_article(
    article_id: uuid.UUID,
    payload: ActorRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> BlogArticleAdmin:
    article = service.get_article(article_id)
    assert_topic_allowed(scope, service.db, article.topic_id)
    return _admin_read(service.approve(article_id, actor=payload.actor))


@router.post("/blog/studio/articles/{article_id}/reject", response_model=BlogArticleAdmin)
def reject_article(
    article_id: uuid.UUID,
    payload: RejectRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> BlogArticleAdmin:
    article = service.get_article(article_id)
    assert_topic_allowed(scope, service.db, article.topic_id)
    return _admin_read(service.reject(article_id, actor=payload.actor, note=payload.note))


@router.post("/blog/studio/articles/{article_id}/schedule", response_model=BlogArticleAdmin)
def schedule_article(
    article_id: uuid.UUID,
    payload: ScheduleRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> BlogArticleAdmin:
    article = service.get_article(article_id)
    assert_topic_allowed(scope, service.db, article.topic_id)
    return _admin_read(service.schedule(article_id, actor=payload.actor, when=payload.scheduled_at))


@router.post("/blog/studio/articles/{article_id}/cancel-schedule", response_model=BlogArticleAdmin)
def cancel_schedule(
    article_id: uuid.UUID,
    payload: ActorRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> BlogArticleAdmin:
    article = service.get_article(article_id)
    assert_topic_allowed(scope, service.db, article.topic_id)
    return _admin_read(service.cancel_schedule(article_id, actor=payload.actor))


@router.post("/blog/studio/articles/{article_id}/publish", response_model=BlogArticleAdmin)
def publish_article(
    article_id: uuid.UUID,
    payload: ActorRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> BlogArticleAdmin:
    """Explicit publication: only approved (or scheduled) articles become public."""
    article = service.get_article(article_id)
    assert_topic_allowed(scope, service.db, article.topic_id)
    published = service.publish(article_id, actor=payload.actor)
    # The article body enters the duplicate-detection archive like every other
    # approved publication, so future candidates stay distinct. Archiving must
    # never fail the publish itself.
    item = service.db.get(ContentItem, published.content_item_id)
    if item is not None:
        try:
            PublishingService(service.db).publish(item)
        except Exception:
            service.db.rollback()
    return _admin_read(service.get_article(article_id))


@router.post("/blog/studio/articles/{article_id}/unpublish", response_model=BlogArticleAdmin)
def unpublish_article(
    article_id: uuid.UUID,
    payload: ActorRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> BlogArticleAdmin:
    article = service.get_article(article_id)
    assert_topic_allowed(scope, service.db, article.topic_id)
    return _admin_read(service.unpublish(article_id, actor=payload.actor))


@router.post("/blog/studio/articles/publish-due")
def publish_due_articles(
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> dict:
    """Publish every scheduled article whose time has arrived (worker tick)."""
    published = service.publish_due()
    return {"published": published, "count": len(published)}


__all__ = ["router"]
