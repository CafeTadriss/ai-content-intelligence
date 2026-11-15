"""File-storage contracts for uploaded and optionally retained raw data."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class StoredFile:
    """Result of persisting a byte payload under a deterministic key."""

    key: str
    path: str
    size_bytes: int
    sha256: str


class FileStorage(Protocol):
    """Minimal file storage abstraction.

    Keys are logical, slash-separated identifiers chosen by the caller (for
    example ``documents/2026/<sha256>.pdf``). Implementations must reject
    absolute keys and path traversal, and must never accept a user-supplied
    path as the key.
    """

    def save(self, key: str, data: bytes, *, content_type: str | None = None) -> StoredFile: ...

    def read(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...


__all__ = ["FileStorage", "StoredFile"]
