"""YouTube URL parsing helpers.

Only the forms approved in the input specification are accepted:
``youtube.com/watch?v=``, ``youtu.be/<id>``, ``youtube.com/shorts/<id>``,
``youtube.com/embed/<id>`` and ``m.youtube.com`` equivalents. Query parameters
and fragments are ignored after the identifier is found.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

_VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
_ALLOWED_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
_SHORT_HOSTS = {"youtu.be", "www.youtu.be"}
_PATH_PREFIXES = ("shorts", "embed")


def _valid_id(candidate: str | None) -> str | None:
    if candidate and _VIDEO_ID_PATTERN.fullmatch(candidate):
        return candidate
    return None


def parse_youtube_video_id(url: str) -> str | None:
    """Return the 11-character video id encoded in ``url``, or ``None``."""
    if not url or not url.strip():
        return None

    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"}:
        return None

    host = (parsed.hostname or "").lower()
    path = parsed.path.strip("/")
    segments = [segment for segment in path.split("/") if segment]

    if host in _SHORT_HOSTS:
        # youtu.be/<id> — additional path segments are not a valid video URL.
        return _valid_id(segments[0]) if len(segments) == 1 else None

    if host not in _ALLOWED_HOSTS:
        return None

    if path == "watch":
        return _valid_id((parse_qs(parsed.query).get("v") or [None])[0])

    if len(segments) == 2 and segments[0] in _PATH_PREFIXES:
        return _valid_id(segments[1])

    return None


def youtube_watch_url(video_id: str) -> str:
    """Return the canonical watch URL for a video id."""
    return f"https://www.youtube.com/watch?v={video_id}"


__all__ = ["parse_youtube_video_id", "youtube_watch_url"]
