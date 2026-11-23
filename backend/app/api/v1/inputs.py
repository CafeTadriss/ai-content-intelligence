"""Manual input endpoints and input-source listing."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, get_category_scope, get_db
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.catalog import Category
from app.schemas.common import Page
from app.schemas.input_contract import InputContract, InputSourceIngestResponse
from app.schemas.sources import (
    InputSourceStats,
    ManualPdfInput,
    ManualTextBatchInput,
    ManualTextBatchResponse,
    ManualTextInput,
    ManualWebInput,
    ManualYouTubeInput,
    normalize_tags,
)
from app.services.input_sources import IngestOutcome
from app.services.manual_input import ManualInputService

router = APIRouter(prefix="/inputs", tags=["inputs"])


def build_service(db: Annotated[Session, Depends(get_db)]) -> ManualInputService:
    """Default service factory; tests override providers through dependency overrides."""
    return ManualInputService(db)


ServiceDep = Annotated[ManualInputService, Depends(build_service)]
ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


def _resolve_category(service: ManualInputService, category_id: uuid.UUID) -> Category:
    """Resolve an active category; inactive categories are treated as missing."""
    category = service.categories.get(category_id)
    if category is None or not category.is_active:
        raise NotFoundError("Category not found or inactive")
    return category


def _response(service: ManualInputService, outcome: IngestOutcome) -> InputSourceIngestResponse:
    return InputSourceIngestResponse(
        source=service.build_contract(outcome.source),
        deduplicated=outcome.deduplicated,
        upgraded=outcome.upgraded,
    )


@router.post("/web", response_model=InputSourceIngestResponse, status_code=201)
def ingest_web(payload: ManualWebInput, service: ServiceDep, scope: ScopeDep) -> InputSourceIngestResponse:
    scope.assert_allowed(payload.category_id)
    category = _resolve_category(service, payload.category_id)
    return _response(service, service.ingest_web(payload, category))


@router.post("/youtube", response_model=InputSourceIngestResponse, status_code=201)
def ingest_youtube(payload: ManualYouTubeInput, service: ServiceDep, scope: ScopeDep) -> InputSourceIngestResponse:
    scope.assert_allowed(payload.category_id)
    category = _resolve_category(service, payload.category_id)
    return _response(service, service.ingest_youtube(payload, category))


@router.post("/text", response_model=InputSourceIngestResponse, status_code=201)
def ingest_text(payload: ManualTextInput, service: ServiceDep, scope: ScopeDep) -> InputSourceIngestResponse:
    scope.assert_allowed(payload.category_id)
    category = _resolve_category(service, payload.category_id)
    return _response(service, service.ingest_text(payload, category))


@router.post("/text/batch", response_model=ManualTextBatchResponse, status_code=201)
def ingest_text_batch(payload: ManualTextBatchInput, service: ServiceDep, scope: ScopeDep) -> ManualTextBatchResponse:
    # Fail fast before any ingestion when a target category is out of scope.
    for item in payload.items:
        scope.assert_allowed(item.category_id)
    category_by_id: dict[uuid.UUID, Category] = {}
    for item in payload.items:
        if item.category_id in category_by_id:
            continue
        category = service.categories.get(item.category_id)
        if category is not None and category.is_active:
            category_by_id[category.id] = category
    return service.ingest_texts(payload.items, category_by_id=category_by_id)


@router.post("/pdf", response_model=InputSourceIngestResponse, status_code=201)
def ingest_pdf(
    service: ServiceDep,
    scope: ScopeDep,
    file: Annotated[UploadFile, File(description="PDF file to store and extract")],
    category_id: Annotated[uuid.UUID, Form()],
    title: Annotated[str | None, Form()] = None,
    note: Annotated[str | None, Form()] = None,
    # Repeated multipart fields are accepted; comma-separated values are also split.
    tags: Annotated[list[str] | None, Form()] = None,
) -> InputSourceIngestResponse:
    scope.assert_allowed(category_id)
    category = _resolve_category(service, category_id)

    raw_tags: list[str] = []
    for value in tags or []:
        raw_tags.extend(value.split(","))
    try:
        normalized_tags = normalize_tags(raw_tags)
    except ValueError as exc:
        raise BusinessRuleError(str(exc), details={"field": "tags"}) from None

    maximum = service.settings.input_pdf_max_bytes
    data = file.file.read(maximum + 1)
    if len(data) > maximum:
        raise BusinessRuleError(
            f"PDF is too large: maximum {maximum} bytes",
            details={"field": "file", "max_bytes": maximum},
        )

    try:
        payload = ManualPdfInput(title=title, note=note, tags=normalized_tags)
    except ValidationError as exc:
        first_error = exc.errors()[0] if exc.errors() else {}
        raise BusinessRuleError(
            str(first_error.get("msg", "Invalid PDF input")),
            details={"field": list(first_error.get("loc", []))},
        ) from None

    outcome = service.ingest_pdf(
        data,
        filename=file.filename or "upload.pdf",
        content_type=file.content_type,
        payload=payload,
        category=category,
    )
    return _response(service, outcome)


@router.get("/stats", response_model=InputSourceStats)
def input_source_stats(service: ServiceDep) -> InputSourceStats:
    return service.stats()


@router.get("", response_model=Page[InputContract])
def list_inputs(
    service: ServiceDep,
    scope: ScopeDep,
    source_type: str | None = None,
    input_method: str | None = None,
    category_id: uuid.UUID | None = None,
    processing_status: str | None = None,
    q: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[InputContract]:
    if scope.is_scoped:
        if category_id is not None:
            scope.assert_allowed(category_id)
        items, total = service.list_sources(
            source_type=source_type,
            input_method=input_method,
            category_id=category_id,
            category_ids=scope.allowed_ids or [],
            processing_status=processing_status,
            search=q,
            limit=limit,
            offset=offset,
        )
    else:
        items, total = service.list_sources(
            source_type=source_type,
            input_method=input_method,
            category_id=category_id,
            processing_status=processing_status,
            search=q,
            limit=limit,
            offset=offset,
        )
    return Page[InputContract](
        items=[service.build_contract(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{source_id}", response_model=InputContract)
def get_input(source_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> InputContract:
    source = service.get_source(source_id)
    if source is None:
        raise NotFoundError("Input source not found")
    scope.assert_allowed(source.category_id)
    return service.build_contract(source)


@router.post("/{source_id}/retry", response_model=InputSourceIngestResponse)
def retry_input(source_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> InputSourceIngestResponse:
    source = service.get_source(source_id)
    if source is None:
        raise NotFoundError("Input source not found")
    scope.assert_allowed(source.category_id)
    return _response(service, service.retry(source_id))


__all__ = ["build_service", "router"]
