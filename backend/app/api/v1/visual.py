"""Visual production endpoints: briefs, prompts, generation, uploads, assets.

Read endpoints are open; mutating endpoints will be wrapped with RBAC by the
auth layer (Stage 9). Upload accepts multipart/form-data; generation and
prompt approval are JSON.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, assert_topic_allowed, get_category_scope, get_db, require_admin, require_editor
from app.core.config import get_settings
from app.models.content import ContentItem
from app.models.intelligence import ImageAsset, ImageProviderConfig, VisualBrief
from app.providers.images.factory import resolve_api_key
from app.schemas.visual import (
    ImageAssetRead,
    ImageGuidelineCreate,
    ImageGuidelineRead,
    ImageProviderConfigCreate,
    ImageProviderConfigRead,
    ImageProviderConfigUpdate,
    ImageProviderModelsResult,
    ImageProviderTestResult,
    VisualBriefCreate,
    VisualBriefRead,
    VisualGenerateRequest,
    VisualPromptApprove,
    VisualPromptUpdate,
)
from app.services.visual import VisualService

router = APIRouter(tags=["visual"])


def _service(db: Annotated[Session, Depends(get_db)]) -> VisualService:
    return VisualService(db)


ServiceDep = Annotated[VisualService, Depends(_service)]

ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


def _assert_item_allowed(scope: CategoryScope, db: Session, item_id: uuid.UUID) -> None:
    """Scope check against the content item's topic.

    A missing item is left to the service (which raises ``NotFoundError``) so
    anonymous-scoped confusion between 403/404 stays consistent.
    """
    if not scope.is_scoped:
        return
    item = db.get(ContentItem, item_id)
    if item is None:
        return
    assert_topic_allowed(scope, db, item.topic_id)


def _assert_brief_allowed(scope: CategoryScope, db: Session, brief_id: uuid.UUID) -> None:
    """Resolve the brief's topic and enforce the caller's category scope."""
    if not scope.is_scoped:
        return
    brief = db.get(VisualBrief, brief_id)
    if brief is None:
        return
    assert_topic_allowed(scope, db, brief.topic_id)


def _assert_asset_allowed(scope: CategoryScope, db: Session, asset_id: uuid.UUID) -> None:
    if not scope.is_scoped:
        return
    asset = db.get(ImageAsset, asset_id)
    if asset is None:
        return
    _assert_brief_allowed(scope, db, asset.visual_brief_id)


def _brief_read(brief) -> VisualBriefRead:
    return VisualBriefRead(
        id=brief.id,
        content_item_id=brief.content_item_id,
        topic_id=brief.topic_id,
        channel=brief.channel,
        placement=brief.placement,
        aspect_ratio=brief.aspect_ratio,
        style_notes=brief.style_notes or {},
        prompt_text=brief.prompt_text,
        prompt_version=brief.prompt_version,
        status=brief.status,
        approved_prompt=brief.approved_prompt,
        approved_by=brief.approved_by,
        approved_at=brief.approved_at,
        guideline_id=brief.guideline_id,
        generation_status=brief.generation_status,
        generation_error=brief.generation_error,
        generation_started_at=brief.generation_started_at,
        generation_completed_at=brief.generation_completed_at,
        created_at=brief.created_at,
    )


def _asset_read(asset) -> ImageAssetRead:
    return ImageAssetRead(
        id=asset.id,
        visual_brief_id=asset.visual_brief_id,
        content_item_id=asset.content_item_id,
        source=asset.source,
        content_type=asset.content_type,
        size_bytes=asset.size_bytes,
        checksum=asset.checksum,
        provider=asset.provider,
        model=asset.model,
        prompt_used=asset.prompt_used,
        status=asset.status,
        is_selected=asset.is_selected,
        original_filename=asset.original_filename,
        created_at=asset.created_at,
    )


# ------------------------------------------------------------------- briefs


@router.post("/content-items/{item_id}/visual-brief", response_model=VisualBriefRead, status_code=201)
def create_visual_brief(
    item_id: uuid.UUID,
    payload: VisualBriefCreate,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> VisualBriefRead:
    _assert_item_allowed(scope, service.db, item_id)
    brief = service.create_brief(item_id, actor=payload.actor, placement=payload.placement)
    return _brief_read(brief)


@router.get("/content-items/{item_id}/visual-briefs", response_model=list[VisualBriefRead])
def list_visual_briefs(item_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> list[VisualBriefRead]:
    _assert_item_allowed(scope, service.db, item_id)
    return [_brief_read(brief) for brief in service.list_briefs_for_item(item_id)]


@router.get("/visual-briefs/{brief_id}", response_model=VisualBriefRead)
def get_visual_brief(brief_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> VisualBriefRead:
    _assert_brief_allowed(scope, service.db, brief_id)
    return _brief_read(service.get_brief(brief_id))


@router.patch("/visual-briefs/{brief_id}/prompt", response_model=VisualBriefRead)
def update_visual_prompt(
    brief_id: uuid.UUID,
    payload: VisualPromptUpdate,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> VisualBriefRead:
    _assert_brief_allowed(scope, service.db, brief_id)
    brief = service.update_prompt(brief_id, payload.prompt_text, actor=payload.actor)
    return _brief_read(brief)


@router.post("/visual-briefs/{brief_id}/approve-prompt", response_model=VisualBriefRead)
def approve_visual_prompt(
    brief_id: uuid.UUID,
    payload: VisualPromptApprove,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> VisualBriefRead:
    """Approve a prompt. Nothing is generated at this step."""
    _assert_brief_allowed(scope, service.db, brief_id)
    brief = service.approve_prompt(
        brief_id,
        approved_prompt=payload.approved_prompt,
        approver=payload.approver,
    )
    return _brief_read(brief)


@router.post("/visual-briefs/{brief_id}/generate", response_model=ImageAssetRead, status_code=201)
def generate_visual(
    brief_id: uuid.UUID,
    payload: VisualGenerateRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> ImageAssetRead:
    """Approve & Generate: generation runs with the exact approved prompt."""
    _assert_brief_allowed(scope, service.db, brief_id)
    if payload.approved_prompt is not None:
        service.approve_prompt(
            brief_id,
            approved_prompt=payload.approved_prompt,
            approver=payload.actor,
        )
    asset = service.generate(brief_id, actor=payload.actor)
    return _asset_read(asset)


# ------------------------------------------------------------------ uploads


@router.post("/visual-briefs/{brief_id}/upload", response_model=ImageAssetRead, status_code=201)
def upload_visual(
    brief_id: uuid.UUID,
    service: ServiceDep,
    scope: ScopeDep,
    file: UploadFile = File(...),
    actor: str = Form(default="system"),
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> ImageAssetRead:
    """Manual upload: a first-class alternative to provider generation."""
    _assert_brief_allowed(scope, service.db, brief_id)

    data = file.file.read()
    content_type = file.content_type or ""
    filename = file.filename or "upload"
    asset = service.upload(
        brief_id,
        data=data,
        filename=filename,
        content_type=content_type,
        actor=actor,
    )
    return _asset_read(asset)


# ------------------------------------------------------------------- assets


@router.get("/content-items/{item_id}/assets", response_model=list[ImageAssetRead])
def list_item_assets(item_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> list[ImageAssetRead]:
    _assert_item_allowed(scope, service.db, item_id)
    return [_asset_read(asset) for asset in service.list_assets(item_id)]


@router.get("/assets/{asset_id}", response_model=ImageAssetRead)
def get_asset(asset_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> ImageAssetRead:
    _assert_asset_allowed(scope, service.db, asset_id)
    return _asset_read(service.get_asset(asset_id))


@router.post("/assets/{asset_id}/select", response_model=ImageAssetRead)
def select_asset(
    asset_id: uuid.UUID,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> ImageAssetRead:
    _assert_asset_allowed(scope, service.db, asset_id)
    return _asset_read(service.select_asset(asset_id))


@router.get("/assets/{asset_id}/file")
def download_asset(asset_id: uuid.UUID, service: ServiceDep, scope: ScopeDep):
    from fastapi import Response

    _assert_asset_allowed(scope, service.db, asset_id)
    asset = service.get_asset(asset_id)
    data = service.read_asset_file(asset_id)
    return Response(
        content=data,
        media_type=asset.content_type,
        headers={"Content-Disposition": f'inline; filename="{asset.id}.{asset.content_type.split("/")[-1]}"'},
    )


# ------------------------------------------------- provider configs / rules


def _read_provider(config: ImageProviderConfig, service: VisualService) -> ImageProviderConfigRead:
    """Map a provider row to its read model.

    ``key_configured`` only says whether the named environment variable
    currently holds a value — the key itself never appears in a response.
    """
    return ImageProviderConfigRead(
        id=config.id,
        name=config.name,
        provider_type=config.provider_type,
        base_url=config.base_url,
        model_name=config.model_name,
        api_key_env_var=config.api_key_env_var,
        extra_settings=config.extra_settings or {},
        is_active=config.is_active,
        is_default=config.is_default,
        models=list(config.models or []),
        key_configured=bool(resolve_api_key(config, get_settings())),
        last_tested_at=config.last_tested_at,
        created_at=config.created_at,
    )


@router.get("/settings/image-providers", response_model=list[ImageProviderConfigRead])
def list_image_providers(service: ServiceDep) -> list[ImageProviderConfigRead]:
    return [_read_provider(config, service) for config in service.list_provider_configs()]


@router.post("/settings/image-providers", response_model=ImageProviderConfigRead, status_code=201)
def create_image_provider(
    payload: ImageProviderConfigCreate,
    service: ServiceDep,
    principal: Annotated[object, Depends(require_admin)],
) -> ImageProviderConfigRead:
    config = service.create_provider_config(
        name=payload.name,
        provider_type=payload.provider_type,
        base_url=payload.base_url,
        model_name=payload.model_name,
        api_key_env_var=payload.api_key_env_var,
        extra_settings=payload.extra_settings,
        is_active=payload.is_active,
        models=payload.models,
        is_default=payload.is_default,
        actor=getattr(principal, "username", None) or getattr(principal, "email", None) or "admin",
    )
    return _read_provider(config, service)


@router.put("/settings/image-providers/{config_id}", response_model=ImageProviderConfigRead)
def update_image_provider(
    config_id: uuid.UUID,
    payload: ImageProviderConfigUpdate,
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_admin)] = None,
) -> ImageProviderConfigRead:
    config = service.update_provider_config(
        config_id,
        base_url=payload.base_url,
        model_name=payload.model_name,
        api_key_env_var=payload.api_key_env_var,
        extra_settings=payload.extra_settings,
        is_active=payload.is_active,
        models=payload.models,
        is_default=payload.is_default,
    )
    return _read_provider(config, service)


@router.delete("/settings/image-providers/{config_id}", status_code=204)
def delete_image_provider(
    config_id: uuid.UUID,
    service: ServiceDep,
    principal: Annotated[object, Depends(require_admin)],
) -> None:
    service.delete_provider_config(config_id, actor=_actor_name(principal))


@router.post("/settings/image-providers/{config_id}/default", response_model=ImageProviderConfigRead)
def set_default_image_provider(
    config_id: uuid.UUID,
    service: ServiceDep,
    principal: Annotated[object, Depends(require_admin)],
) -> ImageProviderConfigRead:
    return _read_provider(service.set_default_provider_config(config_id, actor=_actor_name(principal)), service)


@router.post("/settings/image-providers/{config_id}/test", response_model=ImageProviderTestResult)
def test_image_provider(
    config_id: uuid.UUID,
    service: ServiceDep,
    principal: Annotated[object, Depends(require_admin)],
) -> ImageProviderTestResult:
    """Connection probe: mock checks locally, real providers GET {base}/models."""
    result = service.test_provider_config(config_id, actor=_actor_name(principal))
    return ImageProviderTestResult.model_validate(result)


@router.get("/settings/image-providers/{config_id}/models", response_model=ImageProviderModelsResult)
def list_image_provider_models(
    config_id: uuid.UUID,
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_admin)] = None,
) -> ImageProviderModelsResult:
    """Model names for the admin dropdown: live list, else the saved list."""
    return ImageProviderModelsResult.model_validate(service.list_provider_models(config_id))


def _actor_name(principal: object) -> str:
    return getattr(principal, "username", None) or getattr(principal, "email", None) or "admin"


@router.get("/settings/image-guidelines", response_model=list[ImageGuidelineRead])
def list_image_guidelines(service: ServiceDep) -> list[ImageGuidelineRead]:
    return [
        ImageGuidelineRead(
            id=guideline.id,
            channel=guideline.channel,
            name=guideline.name,
            rules=guideline.rules or {},
            is_active=guideline.is_active,
            created_at=guideline.created_at,
        )
        for guideline in service.list_guidelines()
    ]


@router.post("/settings/image-guidelines", response_model=ImageGuidelineRead, status_code=201)
def create_image_guideline(
    payload: ImageGuidelineCreate,
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_admin)] = None,
) -> ImageGuidelineRead:
    guideline = service.create_guideline(
        channel=payload.channel,
        name=payload.name,
        rules=payload.rules,
        is_active=payload.is_active,
    )
    return ImageGuidelineRead(
        id=guideline.id,
        channel=guideline.channel,
        name=guideline.name,
        rules=guideline.rules or {},
        is_active=guideline.is_active,
        created_at=guideline.created_at,
    )


__all__ = ["router"]
