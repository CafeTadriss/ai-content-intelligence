"""Provider-independent Telegram contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class TelegramSendResult:
    message_id: int
    chat_username: str
    kind: str  # "message" | "photo"
    raw: dict[str, Any] = field(default_factory=dict)


class TelegramError(Exception):
    """A Telegram Bot API failure.

    ``retry_after`` is set when Telegram explicitly asks the caller to wait
    (HTTP 429 / ``parameters.retry_after``); other errors are treated as
    transient up to the job's attempt limit.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "telegram_error",
        status_code: int | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.retry_after = retry_after


class TelegramRateLimited(TelegramError):
    """Telegram asked us to slow down; the job is retried after ``retry_after``."""

    def __init__(self, message: str, *, retry_after: int, status_code: int | None = 429) -> None:
        super().__init__(message, code="telegram_rate_limited", status_code=status_code, retry_after=retry_after)


class TelegramClient(Protocol):
    name: str

    def send_message(self, chat: str, text: str) -> TelegramSendResult:
        """Send a plain-text message. Raises ``TelegramError`` on failure."""
        ...

    def send_photo(
        self,
        chat: str,
        photo: bytes,
        *,
        filename: str,
        caption: str | None = None,
        content_type: str = "image/jpeg",
    ) -> TelegramSendResult:
        """Send a photo with an optional caption. Raises ``TelegramError``."""
        ...
