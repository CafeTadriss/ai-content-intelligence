"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1 import (
    approvals,
    auth,
    categories,
    content,
    courses,
    cycle_sources,
    discovery,
    inputs,
    keywords,
    monitoring,
    opportunities,
    research,
    selections,
    source_discovery,
    tools,
    visual,
    workflows,
    writer_config,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(categories.router)
api_router.include_router(keywords.router)
api_router.include_router(courses.router)
api_router.include_router(discovery.router)
api_router.include_router(cycle_sources.router)
api_router.include_router(monitoring.router)
api_router.include_router(tools.router)
api_router.include_router(workflows.router)
api_router.include_router(inputs.router)
api_router.include_router(source_discovery.router)
api_router.include_router(approvals.router)
api_router.include_router(opportunities.router)
api_router.include_router(visual.router)
api_router.include_router(auth.router)
api_router.include_router(selections.router)
api_router.include_router(research.router)
api_router.include_router(content.router)
api_router.include_router(writer_config.router)
