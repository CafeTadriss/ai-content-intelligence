"""Candidate opportunity (topic cluster) endpoints.

These endpoints expose the clustering output that a human reviews *before*
Deep Research. They are read/curation endpoints; the approval gate itself lives
in the approvals service.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_editor
from app.core.errors import NotFoundError
from app.models.intelligence import TopicCluster
from app.repositories.discovery import DiscoveryCycleRepository
from app.repositories.intelligence import TopicClusterRepository
from app.schemas.opportunities import (
    ClusterBuildRead,
    ClusterMergeRequest,
    ClusterSplitRequest,
    OpportunityListRead,
    OpportunityMemberRead,
    OpportunityRead,
    OpportunitySourceRead,
)
from app.services.clustering import TopicClusteringService

router = APIRouter(tags=["opportunities"])


def _service(db: Annotated[Session, Depends(get_db)]) -> TopicClusteringService:
    return TopicClusteringService(db)


ServiceDep = Annotated[TopicClusteringService, Depends(_service)]


def _opportunity_read(cluster: TopicCluster, members) -> OpportunityRead:
    # Category label is resolved through the first member's relationship; a
    # cluster always constrains all members to one category.
    category_slug = ""
    category_name = ""
    if members:
        topic_category = members[0].category
        if topic_category is not None:
            category_slug = topic_category.slug
            category_name = topic_category.name
    return OpportunityRead(
        id=cluster.id,
        discovery_cycle_id=cluster.discovery_cycle_id,
        category_slug=category_slug,
        category_name=category_name,
        title=cluster.title,
        summary=cluster.summary,
        status=cluster.status,
        member_count=cluster.member_count,
        opportunity_score=cluster.opportunity_score,
        score_breakdown=cluster.score_breakdown or {},
        members=[
            OpportunityMemberRead(
                topic_id=topic.id,
                title=topic.title,
                status=topic.status,
                overall_score=topic.overall_score,
                long_form_suitability=topic.long_form_suitability,
                keyword=topic.original_keyword.keyword if topic.original_keyword else None,
                sources=[
                    OpportunitySourceRead(
                        url=source.url,
                        title=source.title,
                        snippet=source.snippet,
                        provider=source.provider,
                        published_at=(source.source_metadata or {}).get("published_at"),
                    )
                    for source in topic.sources
                ],
            )
            for topic in members
        ],
        created_at=cluster.created_at,
    )


@router.get("/cycles/{cycle_id}/opportunities", response_model=OpportunityListRead)
def list_opportunities(
    cycle_id: uuid.UUID,
    service: ServiceDep,
    category: str | None = Query(default=None, description="Category slug, e.g. ai or academic"),
    status: str | None = Query(default=None),
    min_score: float | None = Query(default=None, ge=0, le=100),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> OpportunityListRead:
    db = service.db
    if DiscoveryCycleRepository(db).get(cycle_id) is None:
        raise NotFoundError("Discovery cycle not found")
    repo = TopicClusterRepository(db)
    clusters, total = repo.list_for_cycle(
        cycle_id,
        category_id=None,
        status=status,
        min_score=min_score,
        search=search,
        limit=500 if category else limit,
        offset=0 if category else offset,
    )
    members_by_cluster: dict[uuid.UUID, list] = {}
    members = repo.list_members([cluster.id for cluster in clusters])
    for member in members:
        members_by_cluster.setdefault(member.cluster_id, []).append(member)

    items: list[OpportunityRead] = []
    for cluster in clusters:
        cluster_members = members_by_cluster.get(cluster.id, [])
        opportunity = _opportunity_read(cluster, cluster_members)
        if category and opportunity.category_slug != category:
            continue
        items.append(opportunity)
    if category:
        total = len(items)
        items = items[offset : offset + limit]
    return OpportunityListRead(items=items, total=total, limit=limit, offset=offset)


@router.get("/opportunities/{cluster_id}", response_model=OpportunityRead)
def get_opportunity(cluster_id: uuid.UUID, service: ServiceDep) -> OpportunityRead:
    repo = TopicClusterRepository(service.db)
    cluster = repo.get(cluster_id)
    if cluster is None:
        raise NotFoundError("Topic cluster not found")
    members = repo.list_members([cluster.id])
    return _opportunity_read(cluster, members)


@router.post("/cycles/{cycle_id}/clusters/rebuild", response_model=ClusterBuildRead)
def rebuild_clusters(
    cycle_id: uuid.UUID,
    service: ServiceDep,
    actor: str = Query(default="system", min_length=1, max_length=120),
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> ClusterBuildRead:
    result = service.rebuild(cycle_id, actor=actor)
    return ClusterBuildRead(**result.as_dict())


@router.post("/clusters/{cluster_id}/merge", response_model=OpportunityRead)
def merge_clusters(
    cluster_id: uuid.UUID,
    payload: ClusterMergeRequest,
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> OpportunityRead:
    cluster = service.merge(cluster_id, payload.source_cluster_ids, actor=payload.actor)
    members = TopicClusterRepository(service.db).list_members([cluster.id])
    return _opportunity_read(cluster, members)


@router.post("/clusters/{cluster_id}/split", response_model=OpportunityRead)
def split_cluster(
    cluster_id: uuid.UUID,
    payload: ClusterSplitRequest,
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> OpportunityRead:
    _original, new_cluster = service.split(
        cluster_id,
        payload.topic_ids,
        title=payload.title,
        actor=payload.actor,
    )
    members = TopicClusterRepository(service.db).list_members([new_cluster.id])
    return _opportunity_read(new_cluster, members)


__all__ = ["router"]
