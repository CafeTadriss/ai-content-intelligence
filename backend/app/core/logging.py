"""Structured logging configuration."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings


def _inject_trace_context(record: logging.LogRecord) -> None:
    """Attach the active OpenTelemetry ids to the record (best-effort)."""

    try:
        from opentelemetry import trace as otel_trace

        context = otel_trace.get_current_span().get_span_context()
        if context is not None and context.is_valid:
            record.trace_id = f"{context.trace_id:032x}"
            record.span_id = f"{context.span_id:016x}"
    except Exception:
        pass


class JsonFormatter(logging.Formatter):
    """Minimal JSON log formatter for production-friendly structured logs."""

    def format(self, record: logging.LogRecord) -> str:
        _inject_trace_context(record)
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for attribute in ("request_id", "workflow_id", "cycle_id", "topic_id", "channel", "trace_id", "span_id"):
            value = getattr(record, attribute, None)
            if value is not None:
                payload[attribute] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(extra)

        return json.dumps(payload, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-8s %(name)s :: %(message)s")


def configure_logging(settings: Settings) -> None:
    """Configure root logging once at process start."""

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if settings.log_json else TextFormatter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(settings.log_level)

    # Third-party noise control.
    for noisy in ("httpx", "httpcore", "urllib3", "ddgs", "trafilatura"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
