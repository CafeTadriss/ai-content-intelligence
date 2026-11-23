"""OpenTelemetry tracing and metrics (Phase 7).

Design rules
------------
* **Off by default.** Without ``OTEL_ENABLED=true`` or an OTLP endpoint the SDK
  is never installed; the API/worker run against no-op providers from
  ``opentelemetry-api`` (which is already a dependency of FastMCP).
* **Optional OTLP export.** With ``OTEL_EXPORTER_OTLP_ENDPOINT`` set, spans and
  metrics are exported over OTLP/HTTP (``/v1/traces``, ``/v1/metrics``).
* **No secrets in telemetry.** Attributes carry ids, names, counts and error
  codes — never prompts, bodies, tokens or connection strings.
* **Test injection.`` ``span_processor``/``metric_reader`` let tests plug
  in-memory exporters; ``reset_telemetry`` exists only for the test suite.

Instrumentation points: HTTP requests (middleware in ``app/main.py``),
workflow executors (``app/services/workflows.py``), the worker poll
(``app/worker.py``), LLM calls (``StructuredLLMClient.generate``) and
Telegram publishing (``TelegramPublishingService.execute``).
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from opentelemetry import metrics, trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.trace import Span, Status, StatusCode

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

_TRACER_NAME = "cafetadris"
_METER_NAME = "cafetadris"

_lock = threading.Lock()
_configured = False
# Shutdown reference counting: each setup activation holds one reference so an
# app lifespan shutdown cannot kill providers installed by another owner.
_active_count = 0

# Instruments are created lazily against whatever meter provider is current;
# with the no-op provider they are free no-ops.
_instruments: dict[str, Any] = {}
_instruments_lock = threading.Lock()


def telemetry_enabled(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.otel_enabled or settings.otel_exporter_otlp_endpoint)


def setup_telemetry(
    settings: Settings | None = None,
    *,
    span_processor: Any | None = None,
    metric_reader: Any | None = None,
) -> bool:
    """Install the SDK once. Returns ``True`` when telemetry is active.

    ``span_processor``/``metric_reader`` are injection points for tests;
    production uses the OTLP exporter.
    """

    global _configured, _active_count
    settings = settings or get_settings()
    with _lock:
        if _configured:
            # Another owner (app lifespan or test harness) already installed
            # the SDK; each activation holds one shutdown reference.
            _active_count += 1
            return True
        if not telemetry_enabled(settings):
            logger.info(
                "telemetry_disabled",
                extra={"extra_fields": {"hint": "set OTEL_ENABLED=true or OTEL_EXPORTER_OTLP_ENDPOINT"}},
            )
            # The no-op API provider stays in charge; nothing else to do.
            _configured = False
            return False

        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

        resource = Resource.create(
            {
                "service.name": settings.otel_service_name,
                "service.version": settings.app_version,
                "deployment.environment": settings.environment,
            }
        )

        sampler = ParentBased(TraceIdRatioBased(min(1.0, max(0.0, settings.otel_trace_sample_ratio))))
        provider = TracerProvider(resource=resource, sampler=sampler)
        processor = span_processor or BatchSpanProcessor(
            OTLPSpanExporter(
                endpoint=_endpoint(settings.otel_exporter_otlp_endpoint, "v1/traces"),
                headers=_headers(settings.otel_exporter_otlp_headers),
            )
        )
        provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)

        reader = metric_reader or PeriodicExportingMetricReader(
            OTLPMetricExporter(
                endpoint=_endpoint(settings.otel_exporter_otlp_endpoint, "v1/metrics"),
                headers=_headers(settings.otel_exporter_otlp_headers),
            ),
            export_interval_millis=settings.otel_metrics_interval_ms,
        )
        meter_provider = MeterProvider(resource=resource, metric_readers=[reader])
        metrics.set_meter_provider(meter_provider)

        _configured = True
        _active_count = 1
        logger.info(
            "telemetry_enabled",
            extra={
                "extra_fields": {
                    "service_name": settings.otel_service_name,
                    "endpoint": settings.otel_exporter_otlp_endpoint,
                }
            },
        )
        return True


def shutdown_telemetry() -> None:
    """Flush and shut down providers (called on process exit).

    A no-op when this process never configured telemetry — shutting down a
    provider installed elsewhere (e.g. a test harness) must never happen.
    """

    global _configured, _active_count
    with _lock:
        if not _configured:
            return
        _active_count -= 1
        if _active_count > 0:
            return  # another owner is still using the providers
        provider = trace.get_tracer_provider()
        shutdown = getattr(provider, "shutdown", None)
        if callable(shutdown):
            try:
                shutdown()
            except Exception:
                logger.exception("telemetry_trace_shutdown_failed")
        meter_provider = metrics.get_meter_provider()
        meter_shutdown = getattr(meter_provider, "shutdown", None)
        if callable(meter_shutdown):
            try:
                meter_shutdown()
            except Exception:
                logger.exception("telemetry_meter_shutdown_failed")
        _configured = False


def reset_telemetry() -> None:
    """Test hook: forget that telemetry was configured.

    The previously installed SDK providers are shut down so repeated test
    configurations do not leak batch workers.
    """

    global _configured, _active_count
    with _lock:
        if _configured:
            shutdown = getattr(trace.get_tracer_provider(), "shutdown", None)
            if callable(shutdown):
                try:
                    shutdown()
                except Exception:
                    logger.exception("telemetry_reset_failed")
        _configured = False
        _active_count = 0
        _instruments.clear()


def get_tracer() -> trace.Tracer:
    return trace.get_tracer(_TRACER_NAME)


def get_meter() -> metrics.Meter:
    return metrics.get_meter(_METER_NAME)


# ----------------------------------------------------------------- spans


def start_span(name: str, attributes: dict[str, Any] | None = None) -> Any:
    """Start a span as the current context (context-manager style)."""

    return get_tracer().start_as_current_span(name, attributes=attributes or {})


def start_workflow_span(workflow_type: str, workflow_id: Any) -> Any:
    return start_span(
        f"workflow.{workflow_type}",
        {"cafetadris.workflow_type": workflow_type, "cafetadris.workflow_id": str(workflow_id)},
    )


def record_span_ok(span: Span | None) -> None:
    if span is not None:
        span.set_status(Status(StatusCode.OK))


def record_span_error(span: Span | None, exc: BaseException) -> None:
    if span is not None:
        span.set_status(Status(StatusCode.ERROR, str(exc)))
        span.record_exception(exc)


def record_span_error_message(span: Span | None, message: str) -> None:
    """Mark a span failed with a plain message (no synthetic exception)."""

    if span is not None:
        span.set_status(Status(StatusCode.ERROR, message))


def current_trace_id() -> str | None:
    """Hex trace id of the active span, or ``None`` (used by the log filter)."""

    span = trace.get_current_span()
    context = span.get_span_context()
    if context is None or not context.is_valid:
        return None
    return f"{context.trace_id:032x}"


# --------------------------------------------------------------- metrics


def _instrument(kind: str, name: str, factory: Any) -> Any:
    with _instruments_lock:
        key = f"{kind}:{name}"
        if key not in _instruments:
            _instruments[key] = factory(get_meter())
        return _instruments[key]


def record_workflow_duration(workflow_type: str, *, ok: bool, duration_ms: int) -> None:
    histogram = _instrument(
        "histogram",
        "cafetadris.workflow.duration",
        lambda meter: meter.create_histogram(
            "cafetadris.workflow.duration",
            unit="ms",
            description="Duration of workflow executions by type.",
        ),
    )
    histogram.record(max(0, duration_ms), {"workflow.type": workflow_type, "ok": str(ok).lower()})


def set_queue_depth(workflows_pending: int, publishing_pending: int) -> None:
    gauge = _instrument(
        "gauge",
        "cafetadris.queue.depth",
        lambda meter: meter.create_gauge(
            "cafetadris.queue.depth",
            unit="{items}",
            description="Durable queue depth for workflows and publishing jobs.",
        ),
    )
    gauge.set(max(0, workflows_pending), {"queue": "workflow"})
    gauge.set(max(0, publishing_pending), {"queue": "publishing"})


def record_llm_tokens(provider: str, model: str, prompt_name: str, *, input_tokens: int, output_tokens: int) -> None:
    counter = _instrument(
        "counter",
        "cafetadris.llm.tokens",
        lambda meter: meter.create_counter(
            "cafetadris.llm.tokens",
            unit="tokens",
            description="LLM token usage by provider, model and prompt.",
        ),
    )
    attributes = {"llm.provider": provider, "llm.model": model, "llm.prompt": prompt_name}
    if input_tokens:
        counter.add(input_tokens, {**attributes, "token.kind": "input"})
    if output_tokens:
        counter.add(output_tokens, {**attributes, "token.kind": "output"})


def record_publish(channel: str, *, status: str, attempts: int = 1) -> None:
    counter = _instrument(
        "counter",
        "cafetadris.publishing.sends",
        lambda meter: meter.create_counter(
            "cafetadris.publishing.sends",
            unit="{jobs}",
            description="Publishing job executions by channel and outcome.",
        ),
    )
    counter.add(max(1, attempts), {"publishing.channel": channel, "publishing.status": status})


# --------------------------------------------------------------- helpers


def _endpoint(base: str | None, path: str) -> str:
    if not base:
        return ""
    return f"{base.rstrip('/')}/{path}"


def _headers(raw: str | None) -> dict[str, str] | None:
    if not raw:
        return None
    headers: dict[str, str] = {}
    for pair in raw.split(","):
        if "=" in pair:
            key, _, value = pair.partition("=")
            headers[key.strip()] = value.strip()
    return headers or None


__all__ = [
    "current_trace_id",
    "get_meter",
    "get_tracer",
    "record_llm_tokens",
    "record_publish",
    "record_span_error",
    "record_span_error_message",
    "record_span_ok",
    "record_workflow_duration",
    "reset_telemetry",
    "set_queue_depth",
    "setup_telemetry",
    "shutdown_telemetry",
    "start_span",
    "start_workflow_span",
    "telemetry_enabled",
]
