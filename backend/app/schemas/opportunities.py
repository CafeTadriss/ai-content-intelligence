"""Topic opportunity (cluster) API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class OpportunitySourceRead(BaseModel):
    url: str
    title: str | None = None
    snippet: str | None = None
    provider: str
    published_at: datetime | None = None


class OpportunityMemberRead(BaseModel):
    topic_id: uuid.UUID
    title: str
    status: str
    overall_score: float
    long_form_suitability: str
    keyword: str | None = None
    sources: list[OpportunitySourceRead] = Field(default_factory=list)


class OpportunityRead(BaseModel):
    id: uuid.UUID
    discovery_cycle_id: uuid.UUID
    category_slug: str
    category_name: str
    title: str
    summary: str | None
    status: str
    member_count: int
    opportunity_score: float
    score_breakdown: dict[str, Any]
    members: list[OpportunityMemberRead] = Field(default_factory=list)
    created_at: datetime


class OpportunityListRead(BaseModel):
    items: list[OpportunityRead]
    total: int
    limit: int
    offset: int


class ClusterBuildRead(BaseModel):
    cycle_id: uuid.UUID
    clusters: int
    assigned_topics: int
    unassigned_topics: int
    rebuilt: bool


class ClusterMergeRequest(BaseModel):
    source_cluster_ids: list[uuid.UUID] = Field(min_length=1)
    actor: str = Field(min_length=1, max_length=120)


class ClusterSplitRequest(BaseModel):
    topic_ids: list[uuid.UUID] = Field(min_length=1)
    title: str = Field(min_length=1, max_length=500)
    actor: str = Field(min_length=1, max_length=120)
