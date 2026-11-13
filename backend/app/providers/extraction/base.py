"""Webpage extraction contracts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class ExtractionResult:
    text: str
    title: str | None
    method: str
    success: bool
    error: str | None = None


class ContentExtractor(Protocol):
    name: str

    def extract(self, html: str, *, url: str) -> ExtractionResult: ...
