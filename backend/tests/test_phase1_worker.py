"""Phase 1: durable workflow worker.

Claiming is atomic (FOR UPDATE SKIP LOCKED), abandoned leases are requeued up
to a bounded number of attempts, and execution mode is configuration.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.core.config import get_settings
from app.models.discovery import DiscoveryCycle
from app.models.enums import DiscoveryCycleStatus, WorkflowStatus
from app.models.workflow import WorkflowRun
from app.repositories.discovery import WorkflowRunRepository


@pytest.fixture()
def cycle(db) -> DiscoveryCycle:
    from app.seed import seed_all

    seed_all(db)
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.PENDING.value,
        target_ai_count=1,
        target_academic_count=1,
        extra_metadata={"fixture": True},
    )
    db.add(cycle)
    db.commit()
    return cycle


def _workflow(db, cycle: DiscoveryCycle, workflow_type: str = "research", **overrides) -> WorkflowRun:
    run = WorkflowRun(
        workflow_type=workflow_type,
        discovery_cycle_id=cycle.id,
        status=WorkflowStatus.PENDING.value,
        **overrides,
    )
    db.add(run)
    db.commit()
    return run


def test_claim_next_is_exclusive_and_marks_owner(db, cycle) -> None:
    run = _workflow(db, cycle)
    first = WorkflowRunRepository(db).claim_next(worker_id="worker-a")
    assert first is not None and first.id == run.id
    assert first.status == WorkflowStatus.RUNNING.value
    assert first.claimed_by == "worker-a"
    assert first.attempts == 1
    assert first.claimed_at is not None and first.heartbeat_at is not None

    # A second claim in a fresh session must not hand over the same row.
    from app.db.session import SessionLocal

    with SessionLocal() as other:
        second = WorkflowRunRepository(other).claim_next(worker_id="worker-b")
        if second is not None:
            assert second.id != run.id


def test_claim_next_returns_none_when_queue_empty(db, cycle) -> None:
    assert WorkflowRunRepository(db).claim_next(worker_id="worker-a") is None


def test_heartbeat_only_refreshes_owned_runs(db, cycle) -> None:
    run = _workflow(db, cycle)
    repo = WorkflowRunRepository(db)
    claimed = repo.claim_next(worker_id="worker-a")
    assert claimed is not None
    old_heartbeat = claimed.heartbeat_at

    refreshed = repo.heartbeat(run.id, worker_id="worker-a")
    assert refreshed is True
    db.refresh(claimed)
    assert claimed.heartbeat_at >= old_heartbeat

    # Another worker's heartbeat must not touch it.
    refreshed_other = repo.heartbeat(run.id, worker_id="worker-b")
    assert refreshed_other is False


def test_release_returns_run_to_queue(db, cycle) -> None:
    run = _workflow(db, cycle)
    repo = WorkflowRunRepository(db)
    repo.claim_next(worker_id="worker-a")
    repo.release(run.id, worker_id="worker-a", reason="graceful-stop")

    db.expire_all()
    released = db.get(WorkflowRun, run.id)
    assert released.status == WorkflowStatus.PENDING.value
    assert released.claimed_by is None
    assert (released.extra_metadata or {}).get("worker_released") == "graceful-stop"


def test_stale_lease_is_requeued_then_failed_after_max_attempts(db, cycle) -> None:
    run = _workflow(db, cycle)
    repo = WorkflowRunRepository(db)

    # First attempt: claim, let the lease expire.
    repo.claim_next(worker_id="worker-a")
    db.execute(
        text("UPDATE workflow_runs SET heartbeat_at = :past WHERE id = :id"),
        {"past": datetime.now(UTC) - timedelta(hours=1), "id": run.id},
    )
    db.commit()
    result = repo.recover_stale(lease_seconds=300, max_attempts=3)
    assert result["requeued"] == 1

    db.expire_all()
    requeued = db.get(WorkflowRun, run.id)
    assert requeued.status == WorkflowStatus.PENDING.value
    assert requeued.claimed_by is None

    # Attempts beyond the bound must fail loudly instead of looping forever.
    for _ in range(3):
        claimed = repo.claim_next(worker_id="worker-a")
        if claimed is None:
            # The run already hit the attempt ceiling and was failed.
            break
        db.execute(
            text("UPDATE workflow_runs SET heartbeat_at = :past WHERE id = :id"),
            {"past": datetime.now(UTC) - timedelta(hours=1), "id": run.id},
        )
        db.commit()
        repo.recover_stale(lease_seconds=300, max_attempts=3)
    db.expire_all()
    final = db.get(WorkflowRun, run.id)
    assert final.status == WorkflowStatus.FAILED.value
    assert "lease expired" in (final.error_message or "").lower()


def test_queue_stats_counts_by_status(db, cycle) -> None:
    _workflow(db, cycle)
    # Only one active run per (type, cycle) is allowed, so use another type.
    _workflow(db, cycle, workflow_type="content_generation")
    repo = WorkflowRunRepository(db)
    repo.claim_next(worker_id="worker-a")
    stats = repo.queue_stats()
    assert stats["running"] == 1
    assert stats["pending"] == 1


def test_dispatch_respects_execution_mode(db, cycle, monkeypatch) -> None:
    from fastapi import BackgroundTasks

    from app.services.dispatch import dispatch_workflow

    run = _workflow(db, cycle)
    background_tasks = BackgroundTasks()

    monkeypatch.setenv("WORKFLOW_EXECUTION_MODE", "worker")
    get_settings.cache_clear()
    try:
        assert dispatch_workflow(background_tasks, run.id, "research") == "worker"
        assert background_tasks.tasks == []
    finally:
        get_settings.cache_clear()
        monkeypatch.delenv("WORKFLOW_EXECUTION_MODE", raising=False)

    assert dispatch_workflow(background_tasks, run.id, "research") == "background"
    assert len(background_tasks.tasks) == 1
