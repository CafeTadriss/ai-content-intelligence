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
from app.models.discovery import DiscoveryCycle
from app.schemas.common import Page
from app.schemas.input_contract import InputContract, InputSourceIngestResponse
from app.schemas.sources import (
    InputSourceStats,
    InputSubmissionCreate,
    InputSubmissionRead,
    InputSubmissionSummary,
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
from app.services.submissions import InputSubmissionService

router = APIRouter(prefix="/inputs", tags=["inputs"])


def build_service(db: Annotated[Session, Depends(get_db)]) -> ManualInputService:
    """Default service factory; tests override providers through dependency overrides."""
    return ManualInputService(db)


def build_submission_service(db: Annotated[Session, Depends(get_db)]) -> InputSubmissionService:
    return InputSubmissionService(db)


ServiceDep = Annotated[ManualInputService, Depends(build_service)]
SubmissionDep = Annotated[InputSubmissionService, Depends(build_submission_service)]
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


def _resolve_submission(
    submissions: InputSubmissionService,
    *,
    submission_id: uuid.UUID | None,
    category_id: uuid.UUID,
    scope: CategoryScope,
):
    """Load and authorize an optional submission before any importer runs."""
    if submission_id is None:
        return None
    submission = submissions.get(submission_id)
    scope.assert_allowed(submission.category_id)
    submissions.ensure_category_matches(submission, category_id)
    return submission


def _attach(
    submissions: InputSubmissionService,
    submission,
    source,
) -> None:
    if submission is not None and source is not None:
        submissions.add_source(submission.id, source)
        if submission.cycle_id is not None:
            # A cycle-bound batch also attaches every successful item to the
            # cycle so discovery sees the same source with priority 1.
            from app.services.cycle_sources import CycleSourceService

            CycleSourceService(submissions.db).attach_source(source, submission.cycle_id)


@router.post("/web", response_model=InputSourceIngestResponse, status_code=201)
def ingest_web(
    payload: ManualWebInput, service: ServiceDep, submissions: SubmissionDep, scope: ScopeDep
) -> InputSourceIngestResponse:
    scope.assert_allowed(payload.category_id)
    category = _resolve_category(service, payload.category_id)
    submission = _resolve_submission(
        submissions, submission_id=payload.submission_id, category_id=payload.category_id, scope=scope
    )
    outcome = service.ingest_web(payload, category)
    _attach(submissions, submission, outcome.source)
    return _response(service, outcome)


@router.post("/youtube", response_model=InputSourceIngestResponse, status_code=201)
def ingest_youtube(
    payload: ManualYouTubeInput, service: ServiceDep, submissions: SubmissionDep, scope: ScopeDep
) -> InputSourceIngestResponse:
    scope.assert_allowed(payload.category_id)
    category = _resolve_category(service, payload.category_id)
    submission = _resolve_submission(
        submissions, submission_id=payload.submission_id, category_id=payload.category_id, scope=scope
    )
    outcome = service.ingest_youtube(payload, category)
    _attach(submissions, submission, outcome.source)
    return _response(service, outcome)


@router.post("/text", response_model=InputSourceIngestResponse, status_code=201)
def ingest_text(
    payload: ManualTextInput, service: ServiceDep, submissions: SubmissionDep, scope: ScopeDep
) -> InputSourceIngestResponse:
    scope.assert_allowed(payload.category_id)
    category = _resolve_category(service, payload.category_id)
    submission = _resolve_submission(
        submissions, submission_id=payload.submission_id, category_id=payload.category_id, scope=scope
    )
    outcome = service.ingest_text(payload, category)
    _attach(submissions, submission, outcome.source)
    return _response(service, outcome)


@router.post("/text/batch", response_model=ManualTextBatchResponse, status_code=201)
def ingest_text_batch(
    payload: ManualTextBatchInput, service: ServiceDep, submissions: SubmissionDep, scope: ScopeDep
) -> ManualTextBatchResponse:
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
    result = service.ingest_texts(payload.items, category_by_id=category_by_id)
    if payload.submission_id is not None:
        # A batch shares one category by design; use the first item's category.
        submission = _resolve_submission(
            submissions,
            submission_id=payload.submission_id,
            category_id=payload.items[0].category_id,
            scope=scope,
        )
        for item in result.items:
            if item.success and item.source is not None:
                _attach(submissions, submission, service.get_source(item.source.source_id))
    return result


@router.post("/pdf", response_model=InputSourceIngestResponse, status_code=201)
def ingest_pdf(
    service: ServiceDep,
    submissions: SubmissionDep,
    scope: ScopeDep,
    file: Annotated[UploadFile, File(description="PDF file to store and extract")],
    category_id: Annotated[uuid.UUID, Form()],
    title: Annotated[str | None, Form()] = None,
    note: Annotated[str | None, Form()] = None,
    submission_id: Annotated[uuid.UUID | None, Form()] = None,
    # Repeated multipart fields are accepted; comma-separated values are also split.
    tags: Annotated[list[str] | None, Form()] = None,
) -> InputSourceIngestResponse:
    scope.assert_allowed(category_id)
    category = _resolve_category(service, category_id)
    submission = _resolve_submission(
        submissions, submission_id=submission_id, category_id=category_id, scope=scope
    )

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
    _attach(submissions, submission, outcome.source)
    return _response(service, outcome)


@router.get("/stats", response_model=InputSourceStats)
def input_source_stats(service: ServiceDep) -> InputSourceStats:
    return service.stats()


# ------------------------------------------------------------ submissions
# Declared before ``/{source_id}`` so the literal path always wins.


@router.post("/submissions", response_model=InputSubmissionRead, status_code=201)
def create_submission(
    payload: InputSubmissionCreate,
    service: ServiceDep,
    submissions: SubmissionDep,
    scope: ScopeDep,
) -> InputSubmissionRead:
    scope.assert_allowed(payload.category_id)
    if payload.cycle_id is not None and submissions.db.get(DiscoveryCycle, payload.cycle_id) is None:
        raise NotFoundError("Discovery cycle not found")
    category = _resolve_category(service, payload.category_id)
    submission = submissions.create(category, payload)
    return submissions.read(submission, contract_builder=service.build_contract)


@router.get("/submissions", response_model=Page[InputSubmissionSummary])
def list_submissions(
    submissions: SubmissionDep,
    scope: ScopeDep,
    category_id: uuid.UUID | None = None,
    cycle_id: uuid.UUID | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[InputSubmissionSummary]:
    if scope.is_scoped:
        if category_id is not None:
            scope.assert_allowed(category_id)
        rows, total = submissions.list(
            category_id=category_id,
            category_ids=scope.allowed_ids or [],
            cycle_id=cycle_id,
            limit=limit,
            offset=offset,
        )
    else:
        rows, total = submissions.list(
            category_id=category_id,
            cycle_id=cycle_id,
            limit=limit,
            offset=offset,
        )
    return Page[InputSubmissionSummary](
        items=[submissions.summary(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/submissions/{submission_id}", response_model=InputSubmissionRead)
def get_submission(
    submission_id: uuid.UUID,
    service: ServiceDep,
    submissions: SubmissionDep,
    scope: ScopeDep,
) -> InputSubmissionRead:
    submission = submissions.get(submission_id)
    scope.assert_allowed(submission.category_id)
    return submissions.read(submission, contract_builder=service.build_contract)


@router.post("/submissions/{submission_id}/retry-failed", response_model=InputSubmissionRead)
def retry_failed_submission(
    submission_id: uuid.UUID,
    service: ServiceDep,
    submissions: SubmissionDep,
    scope: ScopeDep,
) -> InputSubmissionRead:
    submission = submissions.get(submission_id)
    scope.assert_allowed(submission.category_id)
    return submissions.retry_failed(submission, service)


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
