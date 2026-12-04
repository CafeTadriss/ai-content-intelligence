"""API v1 router aggregation."""

from fastapi import APIRouter, Depends

from app.api.deps import require_authentication
from app.api.v1 import (
    admin,
    approvals,
    auth,
    automation,
    blog,
    categories,
    content,
    courses,
    cycle_sources,
    discovery,
    inputs,
    keywords,
    monitoring,
    notifications,
    opportunities,
    publishing,
    research,
    selections,
    source_discovery,
    sources,
    tools,
    visual,
    workflows,
    writer_config,
)

api_router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_authentication)])
api_router.include_router(categories.router)
api_router.include_router(keywords.router)
api_router.include_router(courses.router)
api_router.include_router(discovery.router)
api_router.include_router(cycle_sources.router)
api_router.include_router(monitoring.router)
api_router.include_router(notifications.router)
api_router.include_router(tools.router)
api_router.include_router(workflows.router)
api_router.include_router(inputs.router)
api_router.include_router(sources.router)
api_router.include_router(source_discovery.router)
api_router.include_router(approvals.router)
api_router.include_router(opportunities.router)
api_router.include_router(visual.router)
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(selections.router)
api_router.include_router(research.router)
api_router.include_router(content.router)
api_router.include_router(blog.router)
api_router.include_router(publishing.router)
api_router.include_router(writer_config.router)
api_router.include_router(automation.router)
