"""Content cycle monitoring: stage progress plus a consolidated error feed."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.content import ContentItem
from app.models.discovery import DiscoveryCycle, Topic
from app.models.enums import (
    ContentItemStatus,
    TopicStatus,
    WorkflowStatus,
    WorkflowType,
)
from app.models.sources import InputSource
from app.models.tools import ToolExecution
from app.models.workflow import WorkflowRun
from app.services.pipeline_trace import PipelineTraceService

STAGE_ORDER = (
    WorkflowType.DISCOVERY.value,
    "approval",
    WorkflowType.RESEARCH.value,
    "selection",
    WorkflowType.CONTENT_GENERATION.value,
    WorkflowType.QUALITY_CHECK.value,
    "publishing",
)

STAGE_LABELS = {
    WorkflowType.DISCOVERY.value: "کشف موضوع",
    "approval": "تأیید موضوع",
    WorkflowType.RESEARCH.value: "پژوهش",
    "selection": "انتخاب کانال",
    WorkflowType.CONTENT_GENERATION.value: "تولید محتوا",
    WorkflowType.QUALITY_CHECK.value: "کنترل کیفیت",
    "publishing": "انتشار",
}


@dataclass
class StageState:
    key: str
    label: str
    status: str
    progress: int
    detail: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "progress": self.progress,
            "detail": self.detail,
            "error": self.error,
        }


def _count(db: Session, model: Any, *filters: Any) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*filters)) or 0)


def _workflow_status(workflow: WorkflowRun | None, *, has_output: bool) -> str:
    if workflow is None:
        return "completed" if has_output else "pending"
    if workflow.status == WorkflowStatus.FAILED.value:
        return "failed"
    if workflow.status in (WorkflowStatus.PENDING.value, WorkflowStatus.RUNNING.value):
        return "running"
    if workflow.status == WorkflowStatus.PARTIAL.value:
        return "partial"
    if workflow.status == WorkflowStatus.CANCELLED.value:
        return "cancelled"
    return "completed"


class CycleMonitoringService:
    """Aggregate the state of every stage of one cycle.

    The service never raises for a missing stage; a cycle that has only finished
    discovery is reported with later stages as ``pending``.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def _cycle(self, cycle_id: uuid.UUID) -> DiscoveryCycle:
        cycle = self.db.get(DiscoveryCycle, cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")
        return cycle

    def _tool_log(self, cycle_id: uuid.UUID) -> dict[str, Any]:
        """Recent tool executions and a per-tool summary for one cycle."""
        rows = list(
            self.db.scalars(
                select(ToolExecution)
                .where(ToolExecution.discovery_cycle_id == cycle_id)
                .order_by(ToolExecution.created_at.desc())
                .limit(50)
            )
        )
        grouped = self.db.execute(
            select(
                ToolExecution.tool,
                ToolExecution.status,
                func.count(ToolExecution.id),
                func.max(ToolExecution.duration_ms),
            )
            .where(ToolExecution.discovery_cycle_id == cycle_id)
            .group_by(ToolExecution.tool, ToolExecution.status)
        ).all()
        summary: dict[str, dict[str, Any]] = {}
        for tool, status, count, max_duration in grouped:
            entry = summary.setdefault(
                tool,
                {"tool": tool, "calls": 0, "failed": 0, "max_duration_ms": None},
            )
            entry["calls"] += int(count)
            if status == "failed":
                entry["failed"] += int(count)
            if max_duration is not None:
                entry["max_duration_ms"] = max(
                    entry["max_duration_ms"] or 0.0, float(max_duration)
                )
        return {
            "total": int(
                self.db.scalar(
                    select(func.count())
                    .select_from(ToolExecution)
                    .where(ToolExecution.discovery_cycle_id == cycle_id)
                )
                or 0
            ),
            "summary": sorted(summary.values(), key=lambda item: item["tool"]),
            "recent": [
                {
                    "id": str(row.id),
                    "tool": row.tool,
                    "provider": row.provider,
                    "agent": row.agent,
                    "status": row.status,
                    "duration_ms": row.duration_ms,
                    "workflow_run_id": str(row.workflow_run_id) if row.workflow_run_id else None,
                    "topic_id": str(row.topic_id) if row.topic_id else None,
                    "input_summary": row.input_summary or {},
                    "output_summary": row.output_summary or {},
                    "error": row.error,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ],
        }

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

    def _metrics(self, cycle_id: uuid.UUID) -> dict[str, Any]:
        """Phase 9: derived health metrics for the dashboard cards.

        Read-only and fully derived from existing tables — cache hit rate from
        research-source provenance, fallback/credit figures from the persisted
        search stats, tool error rate from the tool log and token cost from
        ``llm_usage``.
        """
        # --- tool error rate -------------------------------------------------
        tool_total = _count(self.db, ToolExecution, ToolExecution.discovery_cycle_id == cycle_id)
        tool_errors = _count(
            self.db,
            ToolExecution,
            ToolExecution.discovery_cycle_id == cycle_id,
            ToolExecution.status != "success",
        )

        # --- cache hit rate --------------------------------------------------
        from app.models.research import ResearchRun, ResearchSource

        cache_flag = ResearchSource.source_metadata["cache_hit"].astext
        cycle_sources = (
            select(ResearchSource.id)
            .join(ResearchRun, ResearchRun.id == ResearchSource.research_run_id)
            .join(Topic, Topic.id == ResearchRun.topic_id)
            .where(Topic.discovery_cycle_id == cycle_id)
        )
        extracted_total = int(self.db.scalar(select(func.count()).select_from(cycle_sources.subquery())) or 0)
        cache_hits = int(
            self.db.scalar(
                select(func.count()).select_from(cycle_sources.where(cache_flag == "true").subquery())
            )
            or 0
        )

        # --- search fallbacks + credits (persisted per-run search stats) ------
        fallback_count = 0
        credits_used = 0
        max_credits = 0
        search_calls = 0
        search_blocks: list[dict[str, Any]] = []
        for workflow in self._latest_workflows(cycle_id).values():
            stats = (workflow.extra_metadata or {}).get("search")
            if not isinstance(stats, dict):
                continue
            search_blocks.append(stats)
            fallback_count += int(stats.get("fallback_count") or 0)
            credits_used += int(stats.get("credits_used") or 0)
            max_credits += int(stats.get("max_credits") or 0)
            search_calls += int(stats.get("queries") or 0) or int(stats.get("credits_used") or 0)

        # --- LLM token cost --------------------------------------------------
        from app.models.workflow import LLMUsage

        usage_rows = self.db.execute(
            select(
                LLMUsage.provider,
                LLMUsage.model,
                func.count(LLMUsage.id).label("calls"),
                func.coalesce(func.sum(LLMUsage.input_tokens), 0).label("input_tokens"),
                func.coalesce(func.sum(LLMUsage.output_tokens), 0).label("output_tokens"),
            )
            .join(WorkflowRun, WorkflowRun.id == LLMUsage.workflow_run_id)
            .where(WorkflowRun.discovery_cycle_id == cycle_id)
            .group_by(LLMUsage.provider, LLMUsage.model)
            .order_by(func.count(LLMUsage.id).desc())
        ).all()
        by_model = [
            {
                "provider": provider,
                "model": model,
                "calls": int(calls),
                "input_tokens": int(input_tokens or 0),
                "output_tokens": int(output_tokens or 0),
            }
            for provider, model, calls, input_tokens, output_tokens in usage_rows
        ]
        llm_calls = sum(row["calls"] for row in by_model)
        input_tokens = sum(row["input_tokens"] for row in by_model)
        output_tokens = sum(row["output_tokens"] for row in by_model)

        return {
            "tools": {
                "total": tool_total,
                "errors": tool_errors,
                "error_rate": round(tool_errors / tool_total, 4) if tool_total else None,
            },
            "cache": {
                "hits": cache_hits,
                "total": extracted_total,
                "hit_rate": round(cache_hits / extracted_total, 4) if extracted_total else None,
            },
            "search": {
                "fallbacks": fallback_count,
                "calls": search_calls,
                "fallback_rate": round(fallback_count / search_calls, 4) if search_calls else None,
                "credits_used": credits_used,
                "max_credits": max_credits,
            },
            "llm": {
                "calls": llm_calls,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
                "by_model": by_model,
            },
        }

    def build(self, cycle_id: uuid.UUID) -> dict[str, Any]:
        cycle = self._cycle(cycle_id)
        workflows = self._latest_workflows(cycle_id)
        errors: list[dict[str, Any]] = []
        tool_log = self._tool_log(cycle_id)

        if cycle.error_message:
            errors.append(
                {
                    "stage": "discovery",
                    "message": cycle.error_message,
                    "created_at": (cycle.completed_at or cycle.started_at or cycle.created_at).isoformat(),
                }
            )

        topic_counts = {
            row[0]: int(row[1])
            for row in self.db.execute(
                select(Topic.status, func.count(Topic.id))
                .where(Topic.discovery_cycle_id == cycle_id)
                .group_by(Topic.status)
            )
        }
        topics_total = sum(topic_counts.values())
        approved_topics = topic_counts.get(TopicStatus.APPROVED.value, 0)

        content_counts = {
            row[0]: int(row[1])
            for row in self.db.execute(
                select(ContentItem.status, func.count(ContentItem.id))
                .where(ContentItem.discovery_cycle_id == cycle_id)
                .group_by(ContentItem.status)
            )
        }
        content_total = sum(content_counts.values())
        approved_items = content_counts.get(ContentItemStatus.APPROVED.value, 0)

        source_total = _count(self.db, InputSource)
        source_failed = _count(
            self.db,
            InputSource,
            InputSource.processing_status.in_(["failed", "unavailable", "no_extractable_text"]),
        )

        workflow_kinds = (
            WorkflowType.DISCOVERY.value,
            WorkflowType.RESEARCH.value,
            WorkflowType.CONTENT_GENERATION.value,
            WorkflowType.QUALITY_CHECK.value,
        )
        for kind in workflow_kinds:
            workflow = workflows.get(kind)
            if workflow is not None and workflow.error_message:
                errors.append(
                    {
                        "stage": kind,
                        "message": workflow.error_message,
                        "created_at": (workflow.completed_at or workflow.created_at).isoformat(),
                    }
                )

        failed_items = list(
            self.db.scalars(
                select(ContentItem)
                .where(ContentItem.discovery_cycle_id == cycle_id)
                .where(ContentItem.status == ContentItemStatus.FAILED.value)
                .limit(10)
            )
        )
        for item in failed_items:
            if item.error_message:
                errors.append(
                    {
                        "stage": WorkflowType.CONTENT_GENERATION.value,
                        "message": item.error_message,
                        "created_at": item.updated_at.isoformat() if item.updated_at else None,
                        "content_item_id": str(item.id),
                        "channel": item.channel,
                    }
                )

        stages: list[dict[str, Any]] = []
        discovery_workflow = workflows.get(WorkflowType.DISCOVERY.value)
        stages.append(
            StageState(
                key=WorkflowType.DISCOVERY.value,
                label=STAGE_LABELS[WorkflowType.DISCOVERY.value],
                status=_workflow_status(discovery_workflow, has_output=topics_total > 0),
                progress=discovery_workflow.progress if discovery_workflow else (100 if topics_total else 0),
                detail={
                    "topics": topics_total,
                    "target": cycle.total_target,
                    "by_status": topic_counts,
                    "sources_attached": _count(
                        self.db,
                        InputSource,
                        InputSource.discovery["cycle_id"].astext == str(cycle_id),
                    ),
                },
                error=cycle.error_message,
            ).as_dict()
        )

        stages.append(
            StageState(
                key="approval",
                label=STAGE_LABELS["approval"],
                status="completed" if approved_topics else "pending",
                progress=100 if approved_topics else 0,
                detail={
                    "approved": approved_topics,
                    "pending": topic_counts.get(TopicStatus.PENDING_APPROVAL.value, 0),
                    "rejected": topic_counts.get(TopicStatus.REJECTED.value, 0),
                },
            ).as_dict()
        )

        for key in (
            WorkflowType.RESEARCH.value,
            WorkflowType.CONTENT_GENERATION.value,
            WorkflowType.QUALITY_CHECK.value,
        ):
            workflow = workflows.get(key)
            has_output = False
            detail: dict[str, Any] = {}
            if key == WorkflowType.CONTENT_GENERATION.value:
                has_output = content_total > 0
                detail = {"items": content_total, "by_status": content_counts}
            elif key == WorkflowType.RESEARCH.value:
                has_output = bool(approved_topics)
                detail = {"approved_topics": approved_topics}
            elif key == WorkflowType.QUALITY_CHECK.value:
                has_output = content_total > 0
                detail = {"checked": content_counts.get(ContentItemStatus.REVIEW.value, 0) + approved_items}
            stages.append(
                StageState(
                    key=key,
                    label=STAGE_LABELS[key],
                    status=_workflow_status(workflow, has_output=has_output),
                    progress=workflow.progress if workflow else (100 if has_output else 0),
                    detail=detail,
                    error=workflow.error_message if workflow else None,
                ).as_dict()
            )

        stages.append(
            StageState(
                key="publishing",
                label=STAGE_LABELS["publishing"],
                status="completed" if approved_items else "pending",
                progress=100 if approved_items else 0,
                detail={"approved": approved_items, "total": content_total},
                error=None,
            ).as_dict()
        )

        counts = {
            WorkflowStatus.PENDING.value: 0,
            WorkflowStatus.RUNNING.value: 0,
            WorkflowStatus.COMPLETED.value: 0,
            WorkflowStatus.PARTIAL.value: 0,
            WorkflowStatus.FAILED.value: 0,
            WorkflowStatus.CANCELLED.value: 0,
        }
        for workflow in workflows.values():
            counts[workflow.status] = counts.get(workflow.status, 0) + 1

        overall = "completed"
        if any(stage["status"] == "failed" for stage in stages):
            overall = "failed"
        elif any(stage["status"] == "running" for stage in stages):
            overall = "running"
        elif any(stage["status"] in {"pending", "partial"} for stage in stages):
            overall = "in_progress"

        trace = PipelineTraceService(self.db).build(cycle_id)
        metrics = self._metrics(cycle_id)

        return {
            "cycle_id": cycle.id,
            "cycle_status": cycle.status,
            "overall_status": overall,
            "started_at": cycle.started_at,
            "completed_at": cycle.completed_at,
            "stages": stages,
            "active_agent": trace["active_agent"],
            "trace": trace,
            "workflow_counts": counts,
            "errors": errors[:50],
            "sources": {
                "total": source_total,
                "failed": source_failed,
                "attached": _count(
                    self.db,
                    InputSource,
                    InputSource.discovery["cycle_id"].astext == str(cycle_id),
                ),
            },
            "workflows": [
                {
                    "id": workflow.id,
                    "type": workflow.workflow_type,
                    "status": workflow.status,
                    "progress": workflow.progress,
                    "started_at": workflow.started_at,
                    "completed_at": workflow.completed_at,
                    "error_message": workflow.error_message,
                }
                for workflow in workflows.values()
            ],
            "tools": tool_log,
            "metrics": metrics,
            "generated_at": datetime.now(UTC).isoformat(),
        }


__all__ = ["STAGE_ORDER", "CycleMonitoringService"]
