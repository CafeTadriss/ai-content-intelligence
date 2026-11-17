"""Pipeline and agent trace derived from persisted workflow state.

The trace is intentionally read-only: it never writes to the workflow tables and
never calls an external provider. Every entry is reconstructed from the rows the
workers already persist, so the monitoring page can show what an agent received,
what it produced and which tools it used without a second event store.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.discovery import DiscoveryCycle, Topic
from app.models.enums import WorkflowStatus, WorkflowType
from app.models.research import ResearchRun, ResearchSource
from app.models.workflow import WorkflowRun

AGENT_INFO: dict[str, dict[str, str]] = {
    WorkflowType.DISCOVERY.value: {
        "name": "Discovery Agent",
        "label": "عامل کشف موضوع",
        "description": "جست‌وجوی وب، یوتیوب و منابع دستی برای ساختن کاندیدهای چرخه.",
    },
    WorkflowType.RESEARCH.value: {
        "name": "Research Agent",
        "label": "عامل پژوهش",
        "description": "جمع‌آوری منابع، استخراج متن و ساخت بریف پژوهشی قابل استناد.",
    },
    WorkflowType.CONTENT_GENERATION.value: {
        "name": "Writing Agent",
        "label": "عامل تولید محتوا",
        "description": "تولید خروجی کانال‌ها از بریف پژوهشی با پرامپت‌های نویسنده.",
    },
    WorkflowType.QUALITY_CHECK.value: {
        "name": "Quality Agent",
        "label": "عامل کنترل کیفیت",
        "description": "بررسی ساختار، استناد و قواعد تحریریه پیش از انتشار.",
    },
}

STAGE_ORDER = (
    WorkflowType.DISCOVERY.value,
    WorkflowType.RESEARCH.value,
    WorkflowType.CONTENT_GENERATION.value,
    WorkflowType.QUALITY_CHECK.value,
)

_ACTIVE_STATUSES = (WorkflowStatus.PENDING.value, WorkflowStatus.RUNNING.value)

_TOOL_LABELS = {
    "duckduckgo": "جست‌وجوی وب (DuckDuckGo)",
    "youtube": "جست‌وجوی یوتیوب",
    "rss": "فید RSS",
    "web": "دریافت صفحه وب",
    "manual": "ورودی دستی",
    "llm": "مدل زبانی",
    "embeddings": "تعبیه‌سازی برداری",
    "quality": "بررسی کیفیت",
}


@dataclass
class TraceEntry:
    """One agent execution with its observed inputs, outputs and tool calls."""

    stage: str
    agent: str
    agent_label: str
    description: str
    workflow_id: uuid.UUID
    status: str
    progress: int
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: float | None
    inputs: list[dict[str, str]] = field(default_factory=list)
    outputs: list[dict[str, str]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "agent": self.agent,
            "agent_label": self.agent_label,
            "description": self.description,
            "workflow_id": self.workflow_id,
            "status": self.status,
            "progress": self.progress,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "duration_seconds": self.duration_seconds,
            "inputs": self.inputs,
            "outputs": self.outputs,
            "tool_calls": self.tool_calls,
            "error": self.error,
        }


def _pair(label: str, value: Any) -> dict[str, str]:
    if value is None or value == "":
        text = "—"
    elif isinstance(value, bool):
        text = "بله" if value else "خیر"
    else:
        text = str(value)
    return {"label": label, "value": text}


def _tool(name: str, detail: str, *, status: str = "ok", count: int | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": name,
        "label": _TOOL_LABELS.get(name, name),
        "detail": detail,
        "status": status,
    }
    if count is not None:
        payload["count"] = count
    return payload


def _duration(started_at: datetime | None, completed_at: datetime | None) -> float | None:
    if started_at is None:
        return None
    end = completed_at or datetime.now(UTC)
    return round(max(0.0, (end - started_at).total_seconds()), 2)


class PipelineTraceService:
    """Build the agent trace for one discovery cycle."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def build(self, cycle_id: uuid.UUID) -> dict[str, Any]:
        cycle = self.db.get(DiscoveryCycle, cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")

        workflows = self._latest_workflows(cycle_id)
        entries: list[TraceEntry] = []
        for stage in STAGE_ORDER:
            workflow = workflows.get(stage)
            if workflow is None:
                continue
            entries.append(self._entry_for(cycle, workflow))

        active = self._active_agent(workflows)
        return {
            "cycle_id": cycle.id,
            "active_agent": active,
            "entries": [entry.as_dict() for entry in entries],
            "generated_at": datetime.now(UTC),
        }

    # ---------------------------------------------------------------- helpers

    def _latest_workflows(self, cycle_id: uuid.UUID) -> dict[str, WorkflowRun]:
        rows = list(
            self.db.scalars(
                select(WorkflowRun)
                .where(WorkflowRun.discovery_cycle_id == cycle_id)
                .order_by(WorkflowRun.created_at.desc())
            )
        )
        latest: dict[str, WorkflowRun] = {}
        for row in rows:
            latest.setdefault(row.workflow_type, row)
        return latest

    def _active_agent(self, workflows: dict[str, WorkflowRun]) -> dict[str, Any] | None:
        running = [
            workflow for workflow in workflows.values() if workflow.status == WorkflowStatus.RUNNING.value
        ]
        pending = [
            workflow for workflow in workflows.values() if workflow.status == WorkflowStatus.PENDING.value
        ]
        candidate = (running or pending or [None])[0]
        if candidate is None:
            return None
        info = AGENT_INFO.get(candidate.workflow_type, {})
        return {
            "stage": candidate.workflow_type,
            "agent": info.get("name", candidate.workflow_type),
            "agent_label": info.get("label", candidate.workflow_type),
            "workflow_id": candidate.id,
            "status": candidate.status,
            "progress": candidate.progress,
            "started_at": candidate.started_at,
            "current_step": (candidate.extra_metadata or {}).get("current_keyword"),
        }

    def _entry_for(self, cycle: DiscoveryCycle, workflow: WorkflowRun) -> TraceEntry:
        info = AGENT_INFO.get(workflow.workflow_type, {})
        metadata = workflow.extra_metadata or {}
        builder = {
            WorkflowType.DISCOVERY.value: self._discovery_trace,
            WorkflowType.RESEARCH.value: self._research_trace,
            WorkflowType.CONTENT_GENERATION.value: self._content_trace,
            WorkflowType.QUALITY_CHECK.value: self._quality_trace,
        }.get(workflow.workflow_type)
        inputs: list[dict[str, str]] = []
        outputs: list[dict[str, str]] = []
        tool_calls: list[dict[str, Any]] = []
        if builder is not None:
            inputs, outputs, tool_calls = builder(cycle, workflow, metadata)

        return TraceEntry(
            stage=workflow.workflow_type,
            agent=info.get("name", workflow.workflow_type),
            agent_label=info.get("label", workflow.workflow_type),
            description=info.get("description", ""),
            workflow_id=workflow.id,
            status=workflow.status,
            progress=workflow.progress,
            started_at=workflow.started_at,
            completed_at=workflow.completed_at,
            duration_seconds=_duration(workflow.started_at, workflow.completed_at),
            inputs=inputs,
            outputs=outputs,
            tool_calls=tool_calls,
            error=workflow.error_message,
        )

    def _discovery_trace(
        self,
        cycle: DiscoveryCycle,
        workflow: WorkflowRun,
        metadata: dict[str, Any],
    ) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, Any]]]:
        categories = metadata.get("categories") or []
        discovered = 0
        queries = 0
        failed_queries = 0
        tool_calls: list[dict[str, Any]] = []
        for category in categories:
            if not isinstance(category, dict):
                continue
            discovered += int(category.get("discovered") or 0)
            category_queries = int(category.get("queries") or 0)
            category_failed = int(category.get("failed_queries") or 0)
            queries += category_queries
            failed_queries += category_failed
            slug = str(category.get("slug") or category.get("name") or "unknown")
            tool_calls.append(
                _tool(
                    "duckduckgo",
                    f"دسته {slug}",
                    status="degraded" if category_failed else "ok",
                    count=category_queries,
                )
            )

        inputs = [
            _pair("هدف هوش مصنوعی", cycle.target_ai_count),
            _pair("هدف آکادمیک", cycle.target_academic_count),
            _pair("دسته‌های فعال", len(categories) or "—"),
        ]
        if metadata.get("current_keyword"):
            inputs.append(_pair("آخرین جست‌وجو", metadata.get("current_keyword")))
        outputs = [
            _pair("موضوع کشف‌شده", discovered),
            _pair("پرس‌وجوی اجراشده", queries),
            _pair("پرس‌وجوی ناموفق", failed_queries),
        ]
        return inputs, outputs, tool_calls

    def _research_trace(
        self,
        cycle: DiscoveryCycle,
        workflow: WorkflowRun,
        metadata: dict[str, Any],
    ) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, Any]]]:
        providers = self._research_provider_counts(cycle.id)
        tool_calls = [
            _tool(provider, "منبع پژوهش", count=count)
            for provider, count in providers.items()
        ]
        inputs = [
            _pair("موضوعات تأییدشده", metadata.get("total")),
            _pair("حالت اجرا", "اجبار به بازسازی" if metadata.get("force") else "استفاده از بریف موجود"),
        ]
        outputs = [
            _pair("بریف کامل", metadata.get("completed")),
            _pair("بریف ناقص", metadata.get("partial")),
            _pair("ناموفق", metadata.get("failed")),
            _pair("ردشده", metadata.get("skipped")),
        ]
        return inputs, outputs, tool_calls

    def _content_trace(
        self,
        cycle: DiscoveryCycle,
        workflow: WorkflowRun,
        metadata: dict[str, Any],
    ) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, Any]]]:
        channels = ("telegram", "reels", "blog", "youtube")
        tool_calls = [
            _tool("llm", f"تولید {channel}", count=int(metadata.get(channel) or 0))
            for channel in channels
            if int(metadata.get(channel) or 0) > 0
        ]
        inputs = [
            _pair("بریف‌های ورودی", self._brief_count(cycle.id)),
            _pair("مجموع وظایف", metadata.get("total")),
        ]
        outputs = [
            _pair("تولیدشده", metadata.get("generated")),
            _pair("از قبل آماده", metadata.get("skipped")),
            _pair("ناموفق", metadata.get("failed")),
        ]
        return inputs, outputs, tool_calls

    def _quality_trace(
        self,
        cycle: DiscoveryCycle,
        workflow: WorkflowRun,
        metadata: dict[str, Any],
    ) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, Any]]]:
        checked = int(metadata.get("passed") or 0) + int(metadata.get("failed") or 0)
        inputs = [_pair("آیتم‌های بررسی‌شده", checked)]
        outputs = [
            _pair("قبول", metadata.get("passed")),
            _pair("رد", metadata.get("failed")),
            _pair("ردشده", metadata.get("skipped")),
        ]
        tool_calls = [_tool("quality", "کنترل ساختار و استناد", count=checked)]
        return inputs, outputs, tool_calls

    def _research_provider_counts(self, cycle_id: uuid.UUID) -> dict[str, int]:
        provider = ResearchSource.source_metadata["provider"].astext
        rows = self.db.execute(
            select(provider, func.count(ResearchSource.id))
            .join(ResearchRun, ResearchRun.id == ResearchSource.research_run_id)
            .join(Topic, Topic.id == ResearchRun.topic_id)
            .where(Topic.discovery_cycle_id == cycle_id)
            .group_by(provider)
        ).all()
        counts: dict[str, int] = {}
        for provider, count in rows:
            key = provider or "unknown"
            counts[key] = counts.get(key, 0) + int(count)
        return counts

    def _brief_count(self, cycle_id: uuid.UUID) -> int:
        from app.models.research import ResearchBrief

        return int(
            self.db.scalar(
                select(func.count(ResearchBrief.id))
                .join(Topic, Topic.id == ResearchBrief.topic_id)
                .where(Topic.discovery_cycle_id == cycle_id)
            )
            or 0
        )


__all__ = ["AGENT_INFO", "STAGE_ORDER", "PipelineTraceService", "TraceEntry"]
