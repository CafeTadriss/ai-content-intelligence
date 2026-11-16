"""Load published content archives into the pgvector store.

The source files are JSON arrays of published messages. Each entry carries the
canal, date, link, text and category. The loader derives a title from the first
line of the text and vectorizes the whole document so future candidates can be
compared against it.

Usage::

    python -m app.cli.load_embeddings data/ai.json
    python -m app.cli.load_embeddings data/ai.json --dry-run
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.services.embeddings import EmbeddingsService

logger = logging.getLogger(__name__)

_TITLE_LIMIT = 200


@dataclass
class LoadStats:
    file: str
    total: int = 0
    stored: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "total": self.total,
            "stored": self.stored,
            "skipped": self.skipped,
            "failed": self.failed,
            "errors": self.errors[:20],
        }


def _title_from_text(text: str) -> str:
    for line in (text or "").splitlines():
        cleaned = line.strip().strip("🧠✔️🟠")
        if cleaned:
            return cleaned[:_TITLE_LIMIT]
    return "بدون عنوان"


def _parse_date(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _resolve_path(path: str | Path) -> Path:
    """Find the archive file from a Docker or a host working directory."""
    candidate = Path(path)
    if candidate.is_absolute() or candidate.exists():
        return candidate
    # app/services/vector_loader.py -> backend/ -> repository root
    repo_root = Path(__file__).resolve().parents[3]
    for base in (repo_root, repo_root / "backend"):
        alternative = base / candidate
        if alternative.exists():
            return alternative
    return candidate


def load_file(
    db: Session,
    path: str | Path,
    *,
    category_slug: str = "ai",
    dry_run: bool = False,
    service: EmbeddingsService | None = None,
) -> LoadStats:
    file_path = _resolve_path(path)
    stats = LoadStats(file=str(file_path))
    entries = json.loads(file_path.read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError(f"{file_path} must contain a JSON array")

    service = service or EmbeddingsService(db)
    stats.total = len(entries)
    for index, entry in enumerate(entries):
        try:
            text = str(entry.get("text") or "").strip()
            if not text:
                stats.skipped += 1
                continue
            title = _title_from_text(text)
            channel = str(entry.get("channel") or "unknown")
            entry_category = str(entry.get("category") or category_slug).strip().lower() or category_slug
            if dry_run:
                stats.stored += 1
                continue
            stored = service.store(
                category_slug=entry_category,
                channel=channel,
                title=title,
                text=text,
                angle=None,
                link=entry.get("link"),
                source_id=str(entry.get("message_id") or ""),
                published_at=_parse_date(entry.get("date")),
                metadata={
                    "origin": "vector_loader",
                    "file": file_path.name,
                    "message_id": entry.get("message_id"),
                    "model": entry.get("model"),
                },
            )
            if stored is None:
                stats.skipped += 1
            else:
                stats.stored += 1
        except Exception as exc:
            stats.failed += 1
            message = f"row {index}: {type(exc).__name__}: {exc}"
            stats.errors.append(message)
            logger.warning("vector_loader_row_failed", extra={"extra_fields": {"message": message}})

    if not dry_run:
        db.commit()
    return stats


def load_default_file(*, dry_run: bool = False) -> LoadStats:
    from app.core.config import get_settings

    settings = get_settings()
    with SessionLocal() as db:
        return load_file(db, settings.vector_loader_file, dry_run=dry_run)


__all__ = ["LoadStats", "load_default_file", "load_file"]
