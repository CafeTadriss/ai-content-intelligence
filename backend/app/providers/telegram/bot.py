"""Telegram Bot API adapter.

Only the two calls this product needs are implemented (``sendMessage`` and
``sendPhoto``). The token is read from settings and never logged: error messages
include Telegram's ``description`` but never the request URL (which contains the
token).

Retry semantics: HTTP 429 and ``parameters.retry_after`` become
``TelegramRateLimited`` so the caller can schedule an exact retry; every other
failure is a plain ``TelegramError``.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.providers.telegram.base import (
    TelegramClient,
    TelegramError,
    TelegramRateLimited,
    TelegramSendResult,
)


class TelegramBotClient(TelegramClient):
    name = "telegram_bot"

    def __init__(
        self,
        token: str,
        *,
        base_url: str = "https://api.telegram.org",
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not token or not token.strip():
            raise ValueError("Telegram bot token must not be empty")
        self._token = token.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport

    # ------------------------------------------------------------- requests

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self._timeout, transport=self._transport)

    def _post(self, method: str, data: dict[str, Any], files: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self._base_url}/bot{self._token}/{method}"
        try:
            with self._client() as client:
                response = client.post(url, data=data, files=files)
        except httpx.HTTPError as exc:
            raise TelegramError(
                f"Telegram request failed: {exc.__class__.__name__}", code="telegram_transport"
            ) from exc

        payload: dict[str, Any]
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if response.status_code == 429:
            retry_after = _retry_after(payload, response)
            raise TelegramRateLimited(
                payload.get("description") or "Telegram rate limit reached",
                retry_after=retry_after,
                status_code=response.status_code,
            )
        if response.status_code >= 400 or not payload.get("ok", False):
            raise TelegramError(
                payload.get("description") or f"Telegram returned HTTP {response.status_code}",
                code="telegram_rejected",
                status_code=response.status_code,
            )
        result = payload.get("result") or {}
        if not isinstance(result, dict):
            raise TelegramError("Telegram returned an unexpected payload", code="telegram_protocol")
        return result

    # ---------------------------------------------------------------- calls

    def send_message(self, chat: str, text: str) -> TelegramSendResult:
        result = self._post(
            "sendMessage",
            {"chat_id": chat, "text": text, "disable_web_page_preview": "true"},
        )
        return _result(result, chat, kind="message")

    def send_photo(
        self,
        chat: str,
        photo: bytes,
        *,
        filename: str,
        caption: str | None = None,
        content_type: str = "image/jpeg",
    ) -> TelegramSendResult:
        data: dict[str, Any] = {"chat_id": chat}
        if caption:
            data["caption"] = caption
        result = self._post(
            "sendPhoto",
            data,
            files={"photo": (filename, photo, content_type)},
        )
        return _result(result, chat, kind="photo")


def _result(result: dict[str, Any], chat: str, *, kind: str) -> TelegramSendResult:
    message_id = result.get("message_id")
    if not isinstance(message_id, int):
        raise TelegramError("Telegram response did not include a message_id", code="telegram_protocol")
    return TelegramSendResult(
        message_id=message_id,
        chat_username=str(result.get("chat", {}).get("username") or chat),
        kind=kind,
        raw=result,
    )


def _retry_after(payload: dict[str, Any], response: httpx.Response) -> int:
    parameters = payload.get("parameters") or {}
    value = parameters.get("retry_after")
    if isinstance(value, int) and value > 0:
        return value
    header = response.headers.get("Retry-After")
    if header and header.isdigit():
        return max(1, int(header))
    return 5


def build_telegram_client(settings: Settings | None = None) -> TelegramBotClient | None:
    """Return a configured client, or ``None`` when no bot token is set."""

    settings = settings or get_settings()
    token = settings.telegram_bot_token
    if token is None or not token.get_secret_value().strip():
        return None
    return TelegramBotClient(
        token.get_secret_value(),
        base_url=settings.telegram_api_base_url,
        timeout=settings.telegram_timeout_seconds,
    )
