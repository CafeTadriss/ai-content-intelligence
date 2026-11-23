"""Telegram publishing providers: bot adapter, fake and formatting helpers."""

from app.providers.telegram.base import (
    TelegramClient,
    TelegramError,
    TelegramRateLimited,
    TelegramSendResult,
)
from app.providers.telegram.bot import TelegramBotClient, build_telegram_client
from app.providers.telegram.fake import FakeTelegramClient
from app.providers.telegram.formatting import (
    TELEGRAM_CAPTION_LIMIT,
    TELEGRAM_TEXT_LIMIT,
    split_for_caption,
    split_message,
)

__all__ = [
    "TELEGRAM_CAPTION_LIMIT",
    "TELEGRAM_TEXT_LIMIT",
    "FakeTelegramClient",
    "TelegramBotClient",
    "TelegramClient",
    "TelegramError",
    "TelegramRateLimited",
    "TelegramSendResult",
    "build_telegram_client",
    "split_for_caption",
    "split_message",
]
