"""Cross-module helpers: URL normalization, dedupe keys and input priority.

These helpers are intentionally dependency-free (standard library only) so that
services, providers and tests can share one canonical definition of source
identity.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from enum import Enum
from urllib.parse import parse_qsl, urlencode, urlsplit

# Query parameters that never identify a resource and must not affect dedupe.
TRACKING_PARAM_PREFIXES: tuple[str, ...] = ("utm_",)
TRACKING_PARAMS: frozenset[str] = frozenset({"fbclid", "gclid", "ref", "source"})

DEFAULT_PORTS: Mapping[str, int] = {
    "http": 80,
    "https": 443,
}
PRIORITIES: Mapping[str, int] = {"manual": 1, "automated": 2}


def _enum_value(value: str | Enum) -> str:
    """Return the plain string value for both enums and raw strings."""
    if isinstance(value, Enum):
        value = value.value
    return str(value).strip().lower()


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _is_tracking_param(name: str) -> bool:
    lowered = name.lower()
    return lowered in TRACKING_PARAMS or lowered.startswith(TRACKING_PARAM_PREFIXES)


def normalize_url(url: str) -> str:
    """Normalize a URL for stable identity comparison.

    Rules: the scheme and host are lowercased, default ports (80/443) are
    dropped, the fragment is removed, tracking parameters (``utm_*``,
    ``fbclid``, ``gclid``, ``ref``, ``source``) are dropped, remaining query
    parameters are sorted, the path keeps its original case and an empty path
    becomes ``/``.

    Credentials in the URL (userinfo) are dropped and internationalized
    hostnames are not rewritten; both are outside the dedupe contract. Input
    without an authority is returned trimmed and otherwise untouched because
    there is nothing safe to normalize.
    """
    if not url or not url.strip():
        return ""

    trimmed = url.strip()
    parsed = urlsplit(trimmed)
    if not parsed.scheme or not parsed.netloc:
        return trimmed

    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if ":" in host and not host.startswith("["):
        # IPv6 literals must keep their brackets when the host is rebuilt.
        host = f"[{host}]"

    try:
        port: int | None = parsed.port
    except ValueError:
        port = None
    keep_port = port is not None and port != DEFAULT_PORTS.get(scheme)
    netloc = f"{host}:{port}" if keep_port else host

    query_pairs = [
        (name, value) for name, value in parse_qsl(parsed.query, keep_blank_values=True) if not _is_tracking_param(name)
    ]
    query = urlencode(sorted(query_pairs))
    path = parsed.path or "/"

    normalized = f"{scheme}://{netloc}{path}"
    if query:
        normalized = f"{normalized}?{query}"
    return normalized


def canonical_dedupe_key(
    source_type: str,
    *,
    url: str | None = None,
    video_id: str | None = None,
    item_id: str | None = None,
    sha256: str | None = None,
    category_slug: str | None = None,
) -> str | None:
    """Derive the stable dedupe key for a source (spec section 5).

    - ``youtube``: ``youtube:{video_id}``
    - ``web``: ``web:{normalized_url}``
    - ``rss``: ``rss:{item_id}``, falling back to ``web:{normalized_url}``
    - ``pdf``: ``pdf:{sha256}``
    - ``text``: ``text:{category_slug}:{sha256}``

    Returns ``None`` when an input required by the key is missing, so callers
    can persist an un-deduped source instead of inventing identity. Only an
    unknown ``source_type`` raises ``ValueError``.
    """
    normalized_type = _enum_value(source_type)
    digest = _clean(sha256)
    if digest is not None:
        digest = digest.lower()

    if normalized_type == "youtube":
        identifier = _clean(video_id)
        return f"youtube:{identifier}" if identifier else None

    if normalized_type == "web":
        cleaned_url = _clean(url)
        if cleaned_url is None:
            return None
        return f"web:{normalize_url(cleaned_url)}"

    if normalized_type == "rss":
        identifier = _clean(item_id)
        if identifier:
            return f"rss:{identifier}"
        cleaned_url = _clean(url)
        return f"web:{normalize_url(cleaned_url)}" if cleaned_url else None

    if normalized_type == "pdf":
        return f"pdf:{digest}" if digest else None

    if normalized_type == "text":
        slug = _clean(category_slug)
        if slug is None or digest is None:
            return None
        return f"text:{slug.lower()}:{digest}"

    raise ValueError(f"Unknown source type: {source_type!r}")


def priority_for(input_method: str) -> int:
    """Manual input is served first (1); automated discovery second (2)."""
    normalized = _enum_value(input_method)
    try:
        return PRIORITIES[normalized]
    except KeyError:
        raise ValueError(f"Unknown input method: {input_method!r}") from None


def sha256_hex(data: bytes | str) -> str:
    """Return the lowercase SHA256 hex digest of UTF-8 text or raw bytes."""
    payload = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    return hashlib.sha256(payload).hexdigest()


__all__ = [
    "DEFAULT_PORTS",
    "PRIORITIES",
    "TRACKING_PARAMS",
    "TRACKING_PARAM_PREFIXES",
    "canonical_dedupe_key",
    "normalize_url",
    "priority_for",
    "sha256_hex",
]
