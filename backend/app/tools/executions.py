"""Structured tool-execution logging.

Every external tool call can be wrapped with :meth:`ToolExecutionLogger.execute`
or recorded with :meth:`ToolExecutionLogger.record`. The logger:

* attributes the call to workflow / cycle / topic / agent;
* measures wall-clock duration;
* stores a bounded, redacted summary of inputs and outputs — never a raw
  payload and never a secret;
* writes through its own short-lived session, so a caller's rollback (for
  example on a cancelled workflow) cannot erase the audit trail, and a failed
  tool call is still recorded.
"""

from __future__ import annotations

import logging
import re
import time
import uuid as uuid_module
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.db.session import SessionLocal
from app.models.tools import ToolExecution

logger = logging.getLogger(__name__)

MAX_SUMMARY_ITEMS = 12
MAX_LIST_ITEMS = 10
MAX_STRING_CHARS = 200
MAX_ERROR_CHARS = 500

_SECRET_KEY_PATTERN = re.compile(
    r"(api[-_]?key|token|secret|password|passwd|authorization|credential)",
    re.IGNORECASE,
)


def redact(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact secrets and bound the size of a summary value."""
    if _depth > 4:
        return "[depth]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:MAX_STRING_CHARS]
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= MAX_SUMMARY_ITEMS:
                redacted["[truncated]"] = True
                break
            text_key = str(key)
            if _SECRET_KEY_PATTERN.search(text_key):
                redacted[text_key] = "[redacted]"
            else:
                redacted[text_key] = redact(item, _depth=_depth + 1)
        return redacted
    if isinstance(value, (list, tuple)):
        items = list(value)[:MAX_LIST_ITEMS]
        return [redact(item, _depth=_depth + 1) for item in items]
    # Anything else (objects, UUIDs, datetimes) becomes a bounded string.
    return str(value)[:MAX_STRING_CHARS]


@dataclass
class ToolContext:
    """Attribution for one tool execution."""

    workflow_run_id: str | None = None
    discovery_cycle_id: str | None = None
    topic_id: str | None = None
    agent: str | None = None
    retries: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


class ToolExecutionLogger:
    """Writes one ``tool_executions`` row per external call."""

    def __init__(self, session_factory: Callable[[], Any] | None = None) -> None:
        # A dedicated session per record keeps audit rows independent of the
        # caller's transaction (which may roll back after a failure).
        self._session_factory = session_factory or SessionLocal

    def record(
        self,
        *,
        tool: str,
        provider: str | None = None,
        status: str = "success",
        duration_ms: float | None = None,
        retries: int = 0,
        context: ToolContext | None = None,
        input_summary: dict[str, Any] | None = None,
        output_summary: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        context = context or ToolContext()
        try:
            with self._session_factory() as session:
                session.add(
                    ToolExecution(
                        tool=tool,
                        provider=provider,
                        agent=context.agent,
                        status=status,
                        duration_ms=duration_ms,
                        retries=max(0, int(retries)),
                        workflow_run_id=self._uuid(context.workflow_run_id),
                        discovery_cycle_id=self._uuid(context.discovery_cycle_id),
                        topic_id=self._uuid(context.topic_id),
                        input_summary=redact(dict(input_summary or {})),
                        output_summary=redact(dict(output_summary or {})),
                        error=(error or "")[:MAX_ERROR_CHARS] or None,
                    )
                )
                session.commit()
        except Exception:  # pragma: no cover - defensive: logging never breaks the pipeline
            logger.exception("tool_execution_log_failed", extra={"extra_fields": {"tool": tool}})

    def execute(
        self,
        tool: str,
        fn: Callable[..., Any],
        *args: Any,
        context: ToolContext | None = None,
        provider: str | Callable[[Any], str | None] | None = None,
        input_summary: dict[str, Any] | None = None,
        output_summary: Callable[[Any], dict[str, Any]] | dict[str, Any] | None = None,
        retries: int = 0,
        **kwargs: Any,
    ) -> Any:
        """Run ``fn`` once and log the outcome, then return or re-raise."""
        started = time.perf_counter()
        try:
            result = fn(*args, **kwargs)
        except Exception as exc:
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            # A callable provider needs the result, which does not exist on
            # failure; fall back to the static value (or the exception's own
            # provider hint when it carries one).
            failed_provider: str | None = provider if not callable(provider) else None
            if failed_provider is None:
                failed_provider = getattr(exc, "provider", None)
                failed_provider = failed_provider if isinstance(failed_provider, str) else None
            self.record(
                tool=tool,
                provider=failed_provider,
                status="failed",
                duration_ms=elapsed,
                retries=retries,
                context=context,
                input_summary=input_summary,
                error=str(exc),
            )
            raise
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        resolved_provider = provider(result) if callable(provider) else provider
        resolved_output = output_summary(result) if callable(output_summary) else (output_summary or {})
        self.record(
            tool=tool,
            provider=resolved_provider,
            status="success",
            duration_ms=elapsed,
            retries=retries,
            context=context,
            input_summary=input_summary,
            output_summary=resolved_output,
        )
        return result

    @staticmethod
    def _uuid(value: str | None) -> Any:
        if not value:
            return None
        try:
            return uuid_module.UUID(str(value))
        except (ValueError, TypeError):
            return None


__all__ = ["ToolContext", "ToolExecutionLogger", "redact"]
