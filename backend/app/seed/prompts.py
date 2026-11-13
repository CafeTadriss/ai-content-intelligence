"""Register the versioned prompt files in the database registry."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.content import PromptTemplate
from app.prompts import read_prompt_file, read_writer_prompt

PROMPT_MANIFEST = [
    ("research_brief", "research", None, ["research_brief/system_v2.md", "research_brief/user_v2.md"], True),
    (
        "telegram_ai",
        "telegram",
        "ai",
        [
            "telegram/prompts/system_v1.md",
            "telegram/prompts/ai_guideline_v1.md",
            "telegram/prompts/template_v1.md",
            "telegram/prompts/user_v1.md",
        ],
        False,
    ),
    (
        "telegram_academic",
        "telegram",
        "academic",
        [
            "telegram/prompts/system_v1.md",
            "telegram/prompts/academic_guideline_v1.md",
            "telegram/prompts/template_v1.md",
            "telegram/prompts/user_v1.md",
        ],
        False,
    ),
    (
        "reels",
        "instagram_reels",
        None,
        [
            "reels/prompts/system_v1.md",
            "reels/prompts/guideline_v1.md",
            "reels/prompts/template_v1.md",
            "reels/prompts/user_v1.md",
        ],
        False,
    ),
    (
        "blog",
        "blog",
        None,
        [
            "blog/prompts/system_v1.md",
            "blog/prompts/guideline_v1.md",
            "blog/prompts/template_v1.md",
            "blog/prompts/user_v1.md",
        ],
        False,
    ),
    (
        "youtube",
        "youtube",
        None,
        [
            "youtube/prompts/system_v1.md",
            "youtube/prompts/guideline_v1.md",
            "youtube/prompts/template_v1.md",
            "youtube/prompts/user_v1.md",
        ],
        False,
    ),
]
SHARED_FILES = ["base/prompts/system_v1.md", "base/prompts/persian_rules_v1.md"]


@dataclass
class PromptSeedStats:
    created: int = 0
    updated: int = 0
    total: int = 0


def _build_template(paths: list[str], *, research: bool) -> str:
    read = read_prompt_file if research else read_writer_prompt
    blocks = [f"--- {path} ---\n{read(path).strip()}" for path in paths]
    return "\n\n".join(blocks)


def seed_prompt_templates(db: Session) -> PromptSeedStats:
    stats = PromptSeedStats()
    for name, channel, category, paths, research in PROMPT_MANIFEST:
        template = _build_template(paths, research=research)
        checksum = hashlib.sha256(template.encode()).hexdigest()
        existing = db.scalar(
            select(PromptTemplate).where(
                PromptTemplate.name == name,
                PromptTemplate.version == 1,
            )
        )
        if existing is None:
            db.add(
                PromptTemplate(
                    name=name,
                    channel=channel,
                    category=category,
                    version=1,
                    template=template,
                    checksum=checksum,
                    is_active=True,
                )
            )
            stats.created += 1
        elif existing.checksum != checksum:
            existing.template = template
            existing.checksum = checksum
            existing.channel = channel
            existing.category = category
            existing.is_active = True
            stats.updated += 1

    db.commit()
    stats.total = int(db.scalar(select(func.count()).select_from(PromptTemplate)) or 0)
    return stats


__all__ = ["PROMPT_MANIFEST", "SHARED_FILES", "PromptSeedStats", "seed_prompt_templates"]
