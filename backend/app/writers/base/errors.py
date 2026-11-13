"""Writer output validation error."""

from __future__ import annotations

from typing import Any

from app.core.errors import AppError


class WriterValidationError(AppError):
    status_code = 422
    code = "writer_output_invalid"

    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message, details=details)
