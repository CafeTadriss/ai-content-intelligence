"""In-memory Telegram client for tests and local dry runs.

It is never selected by the application: callers must inject it explicitly
(tests) or configure a real bot token. It records every send so tests can assert
exactly what would have gone to Telegram, and can be primed to fail or rate-limit
a number of times before succeeding.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.providers.telegram.base import TelegramRateLimited, TelegramSendResult


@dataclass
class FakeTelegramClient:
    name: str = "telegram_fake"
    # Number of calls that fail with a generic error before succeeding.
    fail_times: int = 0
    # Number of calls that fail with 429 (takes precedence over fail_times).
    rate_limit_times: int = 0
    retry_after: int = 7
    # Set to fail every call (used to test the terminal failed state).
    fail_always: bool = False
    sent: list[dict[str, Any]] = field(default_factory=list)
    _next_message_id: int = 1000

    def _record(self, entry: dict[str, Any]) -> TelegramSendResult:
        if self.rate_limit_times > 0:
            self.rate_limit_times -= 1
            raise TelegramRateLimited("Too Many Requests: retry later", retry_after=self.retry_after)
        if self.fail_always or self.fail_times > 0:
            if self.fail_times > 0:
                self.fail_times -= 1
            raise _fake_error()
        self._next_message_id += 1
        entry["message_id"] = self._next_message_id
        self.sent.append(entry)
        return TelegramSendResult(
            message_id=self._next_message_id,
            chat_username=str(entry["chat"]),
            kind=str(entry["kind"]),
            raw={"fake": True, **entry},
        )

    def send_message(self, chat: str, text: str) -> TelegramSendResult:
        return self._record({"kind": "message", "chat": chat, "text": text})

    def send_photo(
        self,
        chat: str,
        photo: bytes,
        *,
        filename: str,
        caption: str | None = None,
        content_type: str = "image/jpeg",
    ) -> TelegramSendResult:
        return self._record(
            {
                "kind": "photo",
                "chat": chat,
                "caption": caption,
                "filename": filename,
                "content_type": content_type,
                "size_bytes": len(photo),
            }
        )


def _fake_error() -> Exception:
    from app.providers.telegram.base import TelegramError

    return TelegramError("Telegram temporarily unavailable", code="telegram_fake_error", status_code=502)
