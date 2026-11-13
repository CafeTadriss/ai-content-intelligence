"""Versioned prompt loading utilities.

Prompts live in files, never inline in service functions. ``string.Template`` is
used so source text containing braces cannot corrupt substitutions.
"""

from __future__ import annotations

from pathlib import Path
from string import Template

PROMPTS_ROOT = Path(__file__).resolve().parent
WRITERS_ROOT = PROMPTS_ROOT.parent / "writers"


def render_prompt_file(relative_path: str, **values: str) -> str:
    path = PROMPTS_ROOT / relative_path
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {relative_path}")
    return Template(path.read_text(encoding="utf-8")).safe_substitute(**values)


def read_prompt_file(relative_path: str) -> str:
    path = PROMPTS_ROOT / relative_path
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {relative_path}")
    return path.read_text(encoding="utf-8")


def render_writer_prompt(relative_path: str, **values: str) -> str:
    path = WRITERS_ROOT / relative_path
    if not path.exists():
        raise FileNotFoundError(f"Writer prompt template not found: {relative_path}")
    return Template(path.read_text(encoding="utf-8")).safe_substitute(**values)


def read_writer_prompt(relative_path: str) -> str:
    path = WRITERS_ROOT / relative_path
    if not path.exists():
        raise FileNotFoundError(f"Writer prompt template not found: {relative_path}")
    return path.read_text(encoding="utf-8")
