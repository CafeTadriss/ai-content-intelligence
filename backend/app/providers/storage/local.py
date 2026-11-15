"""Local filesystem implementation of the file-storage contract."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path, PurePosixPath

from app.providers.storage.base import StoredFile


class LocalFileStorage:
    """Store files below a single root directory.

    Security rules:
    - keys are relative, slash-separated identifiers;
    - absolute keys, drive letters and any ``..`` segment are rejected;
    - the final path must still resolve inside the root;
    - writes are atomic (temp file in the destination directory + ``os.replace``).
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        if not key or not key.strip():
            raise ValueError("Storage key must not be empty")

        normalized = key.replace("\\", "/").strip()
        candidate = PurePosixPath(normalized)
        if candidate.is_absolute() or normalized.startswith("/"):
            raise ValueError("Storage key must be relative")
        if any(part in {"..", "."} for part in candidate.parts):
            raise ValueError("Storage key must not contain traversal segments")
        if any(part == "" for part in candidate.parts):
            raise ValueError("Storage key must not contain empty segments")

        path = (self.root / Path(*candidate.parts)).resolve()
        if path != self.root and self.root not in path.parents:
            raise ValueError("Storage key escapes the storage root")
        return path

    def save(self, key: str, data: bytes, *, content_type: str | None = None) -> StoredFile:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(data).hexdigest()

        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
        except BaseException:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise

        return StoredFile(key=key, path=str(path), size_bytes=len(data), sha256=digest)

    def read(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._resolve(key).is_file()

    def delete(self, key: str) -> None:
        self._resolve(key).unlink(missing_ok=True)


__all__ = ["LocalFileStorage"]
