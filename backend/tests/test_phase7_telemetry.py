"""Phase 7: OpenTelemetry telemetry — setup rules, spans, metrics, Error Center.

The SDK is installed ONCE per test session against in-memory exporters
(``span_processor``/``metric_reader`` injection — never the network). The
in-memory exporter is cleared between tests. ``setup_telemetry`` keeps its
production contract: disabled by default, idempotent when active.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from pydantic import BaseModel
from sqlalchemy import select

from app.core.config import Settings
from app.telemetry import reset_telemetry, setup_telemetry, telemetry_enabled
from tests.conftest import _headers

# ------------------------------------------------------------------ fixtures

# Filled by the session fixture; the autouse cleaner below must NOT force the
# session fixture to initialize (the disabled-by-default test has to run with
# the SDK uninstalled).
_ACTIVE: dict[str, Any] = {}


@pytest.fixture(scope="session")
def telemetry():
    """Install the SDK once with in-memory exporters (no OTLP, no network)."""

    reset_telemetry()
    exporter = InMemorySpanExporter()
    reader = InMemoryMetricReader()
    installed = setup_telemetry(
        Settings(otel_enabled=True),
        span_processor=SimpleSpanProcessor(exporter),
        metric_reader=reader,
    )
    assert installed is True, "the session telemetry fixture must install the SDK"
    _ACTIVE.update(exporter=exporter, reader=reader)
    yield _ACTIVE
    reset_telemetry()
    _ACTIVE.clear()


@pytest.fixture(autouse=True)
def _fresh_exporter():
    """Clear accumulated spans around every test in this file."""

    if _ACTIVE:
        _ACTIVE["exporter"].clear()
    yield
    if _ACTIVE:
        _ACTIVE["exporter"].clear()


def _spans(telemetry: dict[str, Any], name: str | None = None) -> list[Any]:
    spans = telemetry["exporter"].get_finished_spans()
    if name is None:
        return list(spans)
    return [span for span in spans if span.name == name]


def _metric_names(telemetry: dict[str, Any]) -> set[str]:
    data = telemetry["reader"].get_metrics_data()
    if data is None:
        return set()
    return {
        metric.name
        for resource_metrics in data.resource_metrics
        for scope_metrics in resource_metrics.scope_metrics
        for metric in scope_metrics.metrics
    }


# ------------------------------------------------------- setup & config rules


def test_setup_disabled_by_default() -> None:
    """Must run before the session SDK is installed (pytest file order)."""

    assert setup_telemetry() is False, "without OTEL env vars the SDK stays off"
    assert setup_telemetry() is False, "repeated setup stays off (no partial state)"


def test_telemetry_enabled_rules() -> None:
    assert telemetry_enabled(Settings()) is False
    assert telemetry_enabled(Settings(otel_enabled=True)) is True
    assert telemetry_enabled(Settings(otel_exporter_otlp_endpoint="http://localhost:4318")) is True


def test_setup_is_idempotent(telemetry) -> None:
    assert setup_telemetry(Settings(otel_enabled=True)) is True


# --------------------------------------------------------- http server spans


def test_http_request_span_recorded(client, telemetry) -> None:
    response = client.get("/api/v1/categories")
    assert response.status_code == 200
    spans = _spans(telemetry, "http.request")
    assert spans, "every API request must produce a server span"
    attributes = dict(spans[-1].attributes)
    assert attributes["url.path"] == "/api/v1/categories"
    assert attributes["http.request.method"] == "GET"
    assert attributes["http.response.status_code"] == 200
    assert spans[-1].status.status_code is StatusCode.OK


def test_health_endpoints_skip_spans(client, telemetry) -> None:
    assert client.get("/health").status_code == 200
    assert _spans(telemetry, "http.request") == [], "/health traffic must not create spans"


# ---------------------------------------------------------------- llm spans


def test_llm_span_attributes_and_token_metric(telemetry) -> None:
    from app.providers.llm.client import StructuredLLMClient
    from app.providers.llm.mock import MockLLMProvider

    class _Title(BaseModel):
        title: str

    client = StructuredLLMClient(MockLLMProvider(), max_attempts=1)
    validated, _response = client.generate(
        _Title,
        system_prompt="system",
        user_prompt="user",
        prompt_name="test_prompt",
        prompt_version=3,
        metadata={"task": "telegram_ai"},
    )
    assert validated.title

    spans = _spans(telemetry, "llm.generate")
    assert spans, "the LLM call must be traced"
    attributes = dict(spans[-1].attributes)
    assert attributes["llm.prompt"] == "test_prompt"
    assert attributes["llm.prompt_version"] == 3
    assert attributes["llm.attempt"] == 1
    assert attributes["llm.provider"] == "mock"
    assert attributes["llm.input_tokens"] > 0
    assert attributes["llm.output_tokens"] > 0

    names = _metric_names(telemetry)
    assert "cafetadris.llm.tokens" in names, "token usage must be counted"


def test_llm_provider_failure_marks_span_error(telemetry) -> None:
    from app.core.errors import ProviderError
    from app.providers.llm.base import LLMRequest
    from app.providers.llm.client import StructuredLLMClient

    class _BoomProvider:
        name = "boom"
        model = "boom-1"

        def generate_structured(self, request: LLMRequest) -> None:
            raise ProviderError("simulated provider crash")

    class _Title(BaseModel):
        title: str

    client = StructuredLLMClient(_BoomProvider(), max_attempts=1)
    with pytest.raises(ProviderError):
        client.generate(
            _Title,
            system_prompt="s",
            user_prompt="u",
            prompt_name="boom_prompt",
            prompt_version=1,
        )
    spans = _spans(telemetry, "llm.generate")
    assert spans and spans[-1].status.status_code is StatusCode.ERROR


# -------------------------------------------------------- workflow executors


def test_workflow_span_records_failed_outcome(db, telemetry) -> None:
    """Executors swallow failures and persist FAILED; the span must reflect it."""

    from app.models.enums import WorkflowStatus
    from app.models.workflow import WorkflowRun
    from app.services.workflows import _workflow_telemetry

    run = WorkflowRun(
        workflow_type="research",
        status=WorkflowStatus.FAILED.value,
        error_message="simulated research failure",
        attempts=3,
        max_attempts=3,
    )
    db.add(run)
    db.commit()

    @_workflow_telemetry("research")
    def executor(workflow_id):
        pass  # swallows the failure, like the real executors

    executor(run.id)

    spans = _spans(telemetry, "workflow.research")
    assert spans, "the executor must be traced"
    attributes = dict(spans[-1].attributes)
    assert attributes["cafetadris.workflow_outcome"] == "failed"
    assert spans[-1].status.status_code is StatusCode.ERROR
    assert "cafetadris.workflow.duration" in _metric_names(telemetry)


def test_workflow_span_records_ok_outcome(db, telemetry) -> None:
    from app.models.enums import WorkflowStatus
    from app.models.workflow import WorkflowRun
    from app.services.workflows import _workflow_telemetry

    run = WorkflowRun(workflow_type="quality_check", status=WorkflowStatus.COMPLETED.value)
    db.add(run)
    db.commit()

    @_workflow_telemetry("quality_check")
    def executor(workflow_id):
        pass

    executor(run.id)

    spans = _spans(telemetry, "workflow.quality_check")
    assert spans and spans[-1].status.status_code is StatusCode.OK


# ------------------------------------------------------------------- worker


def test_worker_poll_span_and_queue_depth(db, telemetry, monkeypatch) -> None:
    from app.models.enums import WorkflowStatus
    from app.models.workflow import WorkflowRun
    from app.worker import WorkflowWorker

    # A FAILED run is not claimable, so the poll completes without executing
    # anything; the depth gauge is still emitted (value 0).
    db.add(WorkflowRun(workflow_type="discovery", status=WorkflowStatus.FAILED.value))
    db.commit()
    monkeypatch.setattr(
        "app.services.telegram_publishing.build_telegram_client",
        lambda settings=None: None,
    )

    assert WorkflowWorker(worker_id="telemetry-worker").run_once() is False

    spans = _spans(telemetry, "worker.poll")
    assert spans, "the worker poll must be traced"
    attributes = dict(spans[-1].attributes)
    assert attributes["worker.claimed"] is False

    names = _metric_names(telemetry)
    assert "cafetadris.queue.depth" in names, "queue depth gauge must be recorded"


# --------------------------------------------------------------- publishing


def test_publishing_span_and_counter(db, generated_content_item, telemetry, monkeypatch) -> None:
    from app.models.enums import ContentItemStatus
    from app.providers.telegram.fake import FakeTelegramClient
    from app.services.telegram_publishing import TelegramPublishingService

    fake = FakeTelegramClient()
    monkeypatch.setattr(
        "app.services.telegram_publishing.build_telegram_client",
        lambda settings=None: fake,
    )
    item = generated_content_item
    item.status = ContentItemStatus.APPROVED.value
    db.commit()

    service = TelegramPublishingService(db, client=fake)
    service.upsert_policy(
        category_id=item.topic.category_id,
        actor="admin",
        enabled=True,
        auto_publish=False,
        target_channel="@testchannel",
    )
    job = service.enqueue(item.id, actor="editor")
    sent = service.send_now(job.id, actor="reviewer")
    assert sent.status == "sent"

    spans = _spans(telemetry, "publishing.execute")
    assert spans, "the publish execution must be traced"
    attributes = dict(spans[-1].attributes)
    assert attributes["publishing.channel"] == "telegram"
    assert attributes["publishing.kind"] == "message"
    assert spans[-1].status.status_code is StatusCode.OK

    names = _metric_names(telemetry)
    assert "cafetadris.publishing.sends" in names


# -------------------------------------------------------------------- logs


def test_log_formatter_carries_trace_context(telemetry) -> None:
    from app.core.logging import JsonFormatter
    from app.telemetry import get_tracer

    formatter = JsonFormatter()

    with get_tracer().start_as_current_span("log-context-test"):
        record = logging.LogRecord("test", logging.INFO, "path", 1, "message", None, None)
        payload = json.loads(formatter.format(record))
        assert payload["trace_id"]
        assert payload["span_id"]

    outside = logging.LogRecord("test", logging.INFO, "path", 1, "message", None, None)
    payload_outside = json.loads(formatter.format(outside))
    assert "trace_id" not in payload_outside


# ------------------------------------------------------------- Error Center


def test_error_center_permissions(rbac_client) -> None:
    client, tokens, _ = rbac_client

    anonymous = client.get("/api/v1/admin/errors")
    assert anonymous.status_code == 401

    scoped = client.get("/api/v1/admin/errors", headers=_headers(tokens["ai"]))
    assert scoped.status_code == 403, "category-scoped managers cannot browse system errors"

    admin = client.get("/api/v1/admin/errors", headers=_headers(tokens["admin"]))
    assert admin.status_code == 200
    body = admin.json()
    assert set(body) == {"failed_workflows", "failed_jobs", "failure_events", "counts"}


def test_error_center_lists_real_failures(db, rbac_client) -> None:
    from app.models.enums import WorkflowStatus
    from app.models.intelligence import AuditEvent
    from app.models.workflow import WorkflowRun

    db.add(
        WorkflowRun(
            workflow_type="content_generation",
            status=WorkflowStatus.FAILED.value,
            error_message="مدل پاسخ معتبر نداد",
            attempts=3,
            max_attempts=3,
        )
    )
    db.add(
        AuditEvent(
            event_type="publishing_job_failed",
            entity_type="publishing_job",
            actor="worker",
            details={"reason": "channel_not_found"},
        )
    )
    db.commit()

    client, tokens, _ = rbac_client
    response = client.get("/api/v1/admin/errors", headers=_headers(tokens["admin"]))
    assert response.status_code == 200
    body = response.json()

    types = {run["workflow_type"] for run in body["failed_workflows"]}
    assert "content_generation" in types
    assert body["failed_workflows"][0]["error_message"] == "مدل پاسخ معتبر نداد"

    events = {event["event_type"] for event in body["failure_events"]}
    assert "publishing_job_failed" in events

    assert body["counts"]["failed_workflows"] >= 1
    assert body["counts"]["failure_events"] >= 1
    assert db.scalar(
        select(WorkflowRun.id).where(WorkflowRun.status == WorkflowStatus.FAILED.value)
    )
