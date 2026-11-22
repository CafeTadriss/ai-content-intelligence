"""Topic Intelligence & Clustering Engine.

Groups related discovered topics into explainable content opportunities. The
engine is deliberately deterministic: it combines normalised-title Jaccard
similarity with source diversity and recency, and records every component of
the opportunity score so a human reviewer can audit it.

Embeddings are *not* used as the only signal; the deterministic pass always
runs, which keeps clustering reproducible offline and in tests.
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, NotFoundError
from app.models.discovery import Topic
from app.models.enums import ClusterStatus
from app.models.intelligence import TopicCluster
from app.repositories.discovery import DiscoveryCycleRepository, TopicRepository
from app.repositories.intelligence import AuditRepository, TopicClusterRepository
from app.services.duplicate_checker import token_overlap
from app.services.topic_processing import normalize_text

DEFAULT_SIMILARITY_THRESHOLD = 0.55

# Score composition weights. Kept as module constants so the breakdown can
# state the exact formula that produced the number.
WEIGHT_MEMBER_SCORE = 0.60
WEIGHT_SOURCE_DIVERSITY = 0.25
WEIGHT_RECENCY = 0.15


@dataclass
class ClusterBuildResult:
    cycle_id: uuid.UUID
    clusters: list[TopicCluster]
    assigned_topics: int
    unassigned_topics: int
    rebuilt: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "cycle_id": str(self.cycle_id),
            "clusters": len(self.clusters),
            "assigned_topics": self.assigned_topics,
            "unassigned_topics": self.unassigned_topics,
            "rebuilt": self.rebuilt,
        }


@dataclass
class _Bucket:
    """In-memory cluster while building, before it is persisted."""

    title: str
    normalized_title: str
    topics: list[Topic] = field(default_factory=list)


class TopicClusteringService:
    def __init__(self, db: Session, *, similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD) -> None:
        self.db = db
        self.threshold = similarity_threshold
        self.cycles = DiscoveryCycleRepository(db)
        self.topics = TopicRepository(db)
        self.clusters = TopicClusterRepository(db)
        self.audit = AuditRepository(db)

    # ------------------------------------------------------------------ build

    def rebuild(self, cycle_id: uuid.UUID, *, actor: str = "system") -> ClusterBuildResult:
        """Recompute clusters for a cycle from its persisted topics.

        Idempotent: calling it twice with unchanged topics produces equivalent
        clusters. ``force`` is implicit because callers ask for a rebuild.
        """
        if self.cycles.get(cycle_id) is None:
            raise NotFoundError("Discovery cycle not found")
        topics = self.topics.list_for_cycle(cycle_id, with_sources=True)
        if not topics:
            return ClusterBuildResult(
                cycle_id=cycle_id, clusters=[], assigned_topics=0, unassigned_topics=0, rebuilt=True
            )

        removed = self.clusters.delete_for_cycle(cycle_id)
        self.db.flush()

        # Detach topics before deleting clusters so SET NULL cascades do not
        # leave stale in-memory references.
        for topic in topics:
            topic.cluster_id = None
        self.db.flush()

        by_category: dict[uuid.UUID, list[Topic]] = defaultdict(list)
        for topic in topics:
            by_category[topic.category_id].append(topic)

        persisted: list[TopicCluster] = []
        assigned = 0
        for category_id, category_topics in by_category.items():
            buckets = self._group(category_topics)
            for bucket in buckets:
                cluster = self._persist_bucket(cycle_id, category_id, bucket)
                persisted.append(cluster)
                assigned += len(bucket.topics)

        self.audit.add(
            event_type="clusters_rebuilt",
            entity_type="discovery_cycle",
            entity_id=cycle_id,
            actor=actor,
            details={"removed": removed, "created": len(persisted), "assigned_topics": assigned},
        )
        self.db.commit()
        return ClusterBuildResult(
            cycle_id=cycle_id,
            clusters=persisted,
            assigned_topics=assigned,
            unassigned_topics=len(topics) - assigned,
            rebuilt=True,
        )

    def _group(self, topics: list[Topic]) -> list[_Bucket]:
        """Greedy deterministic grouping ordered by topic score.

        Two topics join the same opportunity when their normalised titles are
        identical, strongly overlapping (Jaccard), share the same keyword and
        at least one meaningful token, or when one title contains the other.
        """
        ordered = sorted(topics, key=lambda topic: (-topic.overall_score, topic.title))
        buckets: list[_Bucket] = []
        for topic in ordered:
            tokens = set(normalize_text(topic.title).split())
            match: _Bucket | None = None
            for bucket in buckets:
                if self._should_join(topic, tokens, bucket):
                    match = bucket
                    break
            if match is None:
                buckets.append(
                    _Bucket(
                        title=topic.title,
                        normalized_title=(topic.normalized_title or normalize_text(topic.title))[:512],
                        topics=[topic],
                    )
                )
            else:
                match.topics.append(topic)
        return buckets

    def _should_join(self, topic: Topic, tokens: set[str], bucket: _Bucket) -> bool:
        same_keyword = (
            topic.original_keyword_id is not None
            and any(member.original_keyword_id == topic.original_keyword_id for member in bucket.topics)
        )
        overlap = token_overlap(topic.title, bucket.title)
        normalized = normalize_text(topic.title)
        representative = normalize_text(bucket.title)
        containment = bool(
            normalized
            and representative
            and (normalized in representative or representative in normalized)
            and min(len(normalized.split()), len(representative.split())) >= 2
        )
        shared_token = bool(tokens & set(representative.split()))
        return bool(
            normalized == representative
            or overlap >= self.threshold
            or containment
            or (same_keyword and shared_token)
        )

    def _persist_bucket(self, cycle_id: uuid.UUID, category_id: uuid.UUID, bucket: _Bucket) -> TopicCluster:
        representative = max(bucket.topics, key=lambda topic: topic.overall_score)
        breakdown = self._score(bucket.topics)
        cluster = TopicCluster(
            discovery_cycle_id=cycle_id,
            category_id=category_id,
            title=representative.title,
            normalized_title=(representative.normalized_title or normalize_text(representative.title))[:512],
            summary=self._summary(bucket.topics),
            member_count=len(bucket.topics),
            opportunity_score=breakdown["composite"],
            score_breakdown=breakdown,
            status=ClusterStatus.ACTIVE.value,
        )
        self.clusters.add(cluster)
        for topic in bucket.topics:
            topic.cluster_id = cluster.id
        self.db.flush()
        return cluster

    # ------------------------------------------------------------------ score

    def _score(self, topics: list[Topic]) -> dict[str, Any]:
        member_score = round(sum(topic.overall_score for topic in topics) / max(1, len(topics)), 2)
        domains = {
            urlsplit(source.url).hostname.lower()
            for topic in topics
            for source in topic.sources
            if source.url and urlsplit(source.url).hostname
        }
        diversity = round(min(100.0, 25.0 + 20.0 * len(domains) + 10.0 * len(topics)), 2)
        recency = self._recency_score(topics)
        composite = round(
            WEIGHT_MEMBER_SCORE * member_score + WEIGHT_SOURCE_DIVERSITY * diversity + WEIGHT_RECENCY * recency,
            2,
        )
        return {
            "composite": composite,
            "member_score": member_score,
            "source_diversity": diversity,
            "recency": recency,
            "member_count": len(topics),
            "distinct_domains": len(domains),
            "weights": {
                "member_score": WEIGHT_MEMBER_SCORE,
                "source_diversity": WEIGHT_SOURCE_DIVERSITY,
                "recency": WEIGHT_RECENCY,
            },
            "formula": (
                "composite = 0.60*member_score + 0.25*source_diversity + 0.15*recency; "
                "scores are deterministic signals, not an objective truth"
            ),
        }

    @staticmethod
    def _recency_score(topics: list[Topic]) -> float:
        now = datetime.now(UTC)
        newest = max((topic.created_at for topic in topics if topic.created_at), default=None)
        if newest is None:
            return 50.0
        if newest.tzinfo is None:
            newest = newest.replace(tzinfo=UTC)
        age = now - newest
        if age <= timedelta(days=2):
            return 100.0
        if age <= timedelta(days=7):
            return 85.0
        if age <= timedelta(days=14):
            return 70.0
        if age <= timedelta(days=30):
            return 55.0
        return 40.0

    @staticmethod
    def _summary(topics: list[Topic]) -> str:
        """Human-readable, evidence-based summary (never invents facts)."""
        titles = [topic.title for topic in topics[:4]]
        if len(topics) == 1:
            return titles[0]
        more = "" if len(topics) <= 4 else f" and {len(topics) - 4} more"
        return "Related discoveries: " + "; ".join(titles) + more

    # ----------------------------------------------------------- manual edits

    def merge(self, target_id: uuid.UUID, source_ids: list[uuid.UUID], *, actor: str) -> TopicCluster:
        target = self._require_cluster(target_id)
        if not source_ids:
            raise BusinessRuleError("At least one source cluster is required for a merge.")
        sources = [self._require_cluster(cluster_id) for cluster_id in source_ids]
        for source in sources:
            if source.id == target.id:
                continue
            self._require_same_scope(target, source)
            members = list(self.db.query(Topic).filter(Topic.cluster_id == source.id).all())
            for topic in members:
                topic.cluster_id = target.id
            source.status = ClusterStatus.MERGED.value
            source.merged_into_id = target.id
            source.member_count = 0

        # The session runs with ``autoflush=False``: without this flush the
        # recount below would miss the members just moved.
        self.db.flush()
        members = list(self.db.query(Topic).filter(Topic.cluster_id == target.id).all())
        target.member_count = len(members)
        target.score_breakdown = self._score(members)
        target.opportunity_score = target.score_breakdown["composite"]
        target.status = ClusterStatus.ACTIVE.value
        self.audit.add(
            event_type="clusters_merged",
            entity_type="topic_cluster",
            entity_id=target.id,
            actor=actor,
            details={"sources": [str(cluster_id) for cluster_id in source_ids], "member_count": len(members)},
        )
        self.db.commit()
        return target

    def split(
        self,
        cluster_id: uuid.UUID,
        topic_ids: list[uuid.UUID],
        *,
        title: str,
        actor: str,
    ) -> tuple[TopicCluster, TopicCluster]:
        original = self._require_cluster(cluster_id)
        if not topic_ids:
            raise BusinessRuleError("Select at least one topic to split into a new cluster.")
        moved = list(self.db.query(Topic).filter(Topic.id.in_(topic_ids)).all())
        if len(moved) != len(set(topic_ids)):
            raise BusinessRuleError("Some selected topics do not exist.")
        for topic in moved:
            if topic.cluster_id != original.id:
                raise BusinessRuleError("Every split topic must belong to the source cluster.")
        if len(moved) >= original.member_count:
            raise BusinessRuleError("A split must leave at least one topic in the original cluster.")

        new_cluster = TopicCluster(
            discovery_cycle_id=original.discovery_cycle_id,
            category_id=original.category_id,
            title=title.strip()[:500] or moved[0].title,
            normalized_title=normalize_text(title or moved[0].title)[:512],
            summary=self._summary(moved),
            member_count=len(moved),
            status=ClusterStatus.ACTIVE.value,
            score_breakdown=self._score(moved),
            opportunity_score=self._score(moved)["composite"],
        )
        self.clusters.add(new_cluster)
        for topic in moved:
            topic.cluster_id = new_cluster.id

        # ``autoflush=False``: flush before recounting or the query below still
        # sees the moved topics as members of the original cluster.
        self.db.flush()
        remaining = list(self.db.query(Topic).filter(Topic.cluster_id == original.id).all())
        original.member_count = len(remaining)
        original.score_breakdown = self._score(remaining)
        original.opportunity_score = original.score_breakdown["composite"]
        self.audit.add(
            event_type="cluster_split",
            entity_type="topic_cluster",
            entity_id=original.id,
            actor=actor,
            details={
                "new_cluster_id": str(new_cluster.id),
                "moved_topics": [str(topic_id) for topic_id in topic_ids],
            },
        )
        self.db.commit()
        return original, new_cluster

    # ---------------------------------------------------------------- helpers

    def _require_cluster(self, cluster_id: uuid.UUID) -> TopicCluster:
        cluster = self.clusters.get(cluster_id)
        if cluster is None:
            raise NotFoundError("Topic cluster not found")
        return cluster

    @staticmethod
    def _require_same_scope(left: TopicCluster, right: TopicCluster) -> None:
        if left.discovery_cycle_id != right.discovery_cycle_id or left.category_id != right.category_id:
            raise BusinessRuleError("Only clusters from the same cycle and category can be merged.")

    def category_counts(self, cycle_id: uuid.UUID) -> dict[str, int]:
        clusters, _ = self.clusters.list_for_cycle(cycle_id)
        counts: Counter[str] = Counter()
        for cluster in clusters:
            counts[str(cluster.category_id)] += 1
        return dict(counts)


__all__ = ["ClusterBuildResult", "TopicClusteringService"]
