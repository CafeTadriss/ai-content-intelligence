"""Embedding providers and pgvector persistence for duplicate detection.

Two interchangeable providers produce 1536-dimensional unit vectors:

* ``openai`` — any OpenAI-compatible ``/embeddings`` endpoint (uses the LLM
  proxy when configured).
* ``local`` — a deterministic hashing bag-of-words embedder. It needs no
  network or API key and still captures token overlap, which is what the
  duplicate rules compare. It is the default in development/test.

Rows record which provider produced their vector; similarity queries only
compare rows from the same provider so vectors are never mixed.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.embeddings import EMBEDDING_DIMENSIONS, PublishedContent
from app.services.topic_processing import normalize_text

logger = logging.getLogger(__name__)

_TOKEN = re.compile(r"[\w\u0600-\u06ff]+", re.UNICODE)


class EmbeddingProvider(Protocol):
    name: str

    def embed(self, text: str) -> list[float]: ...


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return vector
    return [value / norm for value in vector]


class LocalHashingEmbeddingProvider:
    """Deterministic offline embedder based on signed feature hashing.

    Unigrams are weighted 1.0 and bigrams 0.5. Texts that share vocabulary
    land close together under cosine similarity, which is sufficient for the
    two duplicate rules and keeps dev/test fully offline.
    """

    name = "local"

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self.dimensions = dimensions

    def embed(self, text: str) -> list[float]:
        normalized = normalize_text(text or "")
        tokens = _TOKEN.findall(normalized)
        vector = [0.0] * self.dimensions
        if not tokens:
            return vector

        features: list[tuple[str, float]] = [(token, 1.0) for token in tokens]
        features.extend((f"{tokens[i]} {tokens[i + 1]}", 0.5) for i in range(len(tokens) - 1))

        for feature, weight in features:
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[bucket] += sign * weight
        return _normalize(vector)


class OpenAIEmbeddingProvider:
    """OpenAI-compatible ``/embeddings`` client (proxy-aware)."""

    name = "openai"

    def __init__(self, settings: Settings) -> None:
        key = settings.embedding_api_key or settings.llm_api_key
        if key is None:
            raise ValueError("No embedding API key configured")
        self._api_key = key.get_secret_value()
        base = (settings.embedding_base_url or settings.llm_base_url).rstrip("/")
        self._url = f"{base}/embeddings"
        self._model = settings.embedding_model
        self._dimensions = settings.embedding_dimensions
        self._timeout = settings.llm_timeout_seconds
        self._proxy = settings.llm_proxy_url or None

    def embed(self, text: str) -> list[float]:
        payload = {"model": self._model, "input": (text or "")[:8000]}
        with httpx.Client(
            timeout=httpx.Timeout(self._timeout),
            trust_env=False,
            proxy=self._proxy,
            verify=False,
        ) as client:
            response = client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                json=payload,
            )
        response.raise_for_status()
        data = response.json()
        vector = [float(value) for value in data["data"][0]["embedding"]]
        if len(vector) != self._dimensions:
            raise ValueError(f"Embedding dimension mismatch: expected {self._dimensions}, got {len(vector)}")
        return _normalize(vector)


def build_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    settings = settings or get_settings()
    choice = settings.embedding_provider
    if choice == "local":
        return LocalHashingEmbeddingProvider(settings.embedding_dimensions)
    has_key = bool(settings.embedding_api_key or settings.llm_api_key)
    if choice == "openai" or (choice == "auto" and has_key):
        try:
            return OpenAIEmbeddingProvider(settings)
        except ValueError:
            logger.warning("embedding_provider_fallback_local", extra={"extra_fields": {"reason": "no_api_key"}})
    return LocalHashingEmbeddingProvider(settings.embedding_dimensions)


@dataclass
class SimilarContent:
    content: PublishedContent
    similarity: float


class EmbeddingsService:
    """Persist and query vectorized published content."""

    def __init__(self, db: Session, provider: EmbeddingProvider | None = None) -> None:
        self.db = db
        self.provider = provider or build_embedding_provider()

    def embed(self, text: str) -> list[float]:
        try:
            return self.provider.embed(text)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            logger.warning(
                "embedding_provider_failed",
                extra={"extra_fields": {"provider": self.provider.name, "error": type(exc).__name__}},
            )
            fallback = LocalHashingEmbeddingProvider()
            self.provider = fallback
            return fallback.embed(text)

    def store(
        self,
        *,
        category_slug: str,
        channel: str,
        title: str,
        text: str,
        angle: str | None = None,
        link: str | None = None,
        source_id: str | None = None,
        published_at: Any = None,
        metadata: dict[str, Any] | None = None,
    ) -> PublishedContent | None:
        """Store content once (by normalized-text hash). Returns None when it exists."""
        body = (text or "").strip()
        signature = f"{title}\n{angle or ''}\n{body}"
        content_hash = hashlib.sha256(normalize_text(signature).encode("utf-8")).hexdigest()

        exists = self.db.execute(
            select(PublishedContent.id).where(PublishedContent.content_hash == content_hash).limit(1)
        ).first()
        if exists is not None:
            return None

        vector = self.embed(f"{title}\n{angle or ''}\n{body}"[:8000])
        row = PublishedContent(
            category_slug=category_slug,
            channel=channel,
            title=title,
            angle=angle,
            text=body,
            content_hash=content_hash,
            link=link,
            source_id=source_id,
            published_at=published_at,
            embedding=vector,
            extra_metadata={"embedding_provider": self.provider.name, **(metadata or {})},
        )
        self.db.add(row)
        self.db.flush()
        return row

    def find_similar(
        self,
        *,
        text: str,
        category_slug: str,
        channel: str | None = None,
        threshold: float | None = None,
        limit: int = 5,
    ) -> list[SimilarContent]:
        """Return the closest published rows in the same category.

        ``threshold`` is optional: pass it to pre-filter, or omit it and let the
        caller apply the editorial rules (title/angle overlap) to the candidates.
        """
        vector = self.embed(text)
        distance = PublishedContent.embedding.cosine_distance(vector)
        statement = (
            select(PublishedContent, distance.label("distance"))
            .where(PublishedContent.category_slug == category_slug)
            .where(PublishedContent.extra_metadata["embedding_provider"].astext == self.provider.name)
            .order_by(distance)
            .limit(limit)
        )
        if channel is not None:
            statement = statement.where(PublishedContent.channel == channel)

        rows = self.db.execute(statement).all()
        results: list[SimilarContent] = []
        for content, raw_distance in rows:
            similarity = 1.0 - float(raw_distance)
            if threshold is not None and similarity < threshold:
                continue
            results.append(SimilarContent(content=content, similarity=similarity))
        return results

    def count(self, category_slug: str | None = None) -> int:
        statement = select(func.count(PublishedContent.id))
        if category_slug:
            statement = statement.where(PublishedContent.category_slug == category_slug)
        return int(self.db.execute(statement).scalar_one())


__all__ = [
    "EmbeddingsService",
    "LocalHashingEmbeddingProvider",
    "OpenAIEmbeddingProvider",
    "SimilarContent",
    "build_embedding_provider",
]
