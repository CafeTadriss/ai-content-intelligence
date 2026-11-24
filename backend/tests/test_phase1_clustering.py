"""Phase 1: Topic Intelligence & Clustering Engine.

Covers deterministic grouping, explainable scoring, manual merge/split,
idempotent rebuilds and the opportunity API endpoints.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.discovery import DiscoveryCycle, Topic, TopicSource
from app.models.enums import ClusterStatus, DiscoveryCycleStatus, TopicStatus
from app.models.intelligence import TopicCluster
from app.seed import seed_all
from app.services.clustering import TopicClusteringService
from app.services.topic_processing import normalize_title


def _cycle(db: Session, seeded) -> DiscoveryCycle:
    seed_all(db)
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.COMPLETED.value,
        target_ai_count=10,
        target_academic_count=10,
        extra_metadata={"fixture": True},
    )
    db.add(cycle)
    db.flush()
    return cycle


def _add_topic(
    db: Session,
    cycle: DiscoveryCycle,
    category_id: uuid.UUID,
    title: str,
    *,
    score: float = 80.0,
    urls: list[str] | None = None,
    status: str = TopicStatus.DISCOVERED.value,
) -> Topic:
    topic = Topic(
        discovery_cycle_id=cycle.id,
        category_id=category_id,
        title=title,
        normalized_title=normalize_title(title),
        status=status,
        scores={
            "trend": score,
            "relevance": score,
            "educational_value": score,
            "audience_interest": score,
            "course_relevance": score,
        },
        overall_score=score,
        source_metadata={"provider": "fake"},
    )
    db.add(topic)
    db.flush()
    for url in urls or [f"https://example.com/{uuid.uuid4().hex}"]:
        db.add(TopicSource(topic_id=topic.id, url=url, title=title, snippet="", provider="fake", source_metadata={}))
    db.flush()
    return topic


def test_identical_titles_cluster_together(db: Session, seeded) -> None:
    from app.models.catalog import Category

    cycle = _cycle(db, seeded)
    ai = db.scalar(select(Category).where(Category.slug == "ai"))
    first = _add_topic(db, cycle, ai.id, "آموزش پرامپت‌نویسی برای معلمان")
    second = _add_topic(db, cycle, ai.id, "راهنمای آموزش پرامپت‌نویسی برای معلمان")
    unrelated = _add_topic(db, cycle, ai.id, "روش مطالعه‌ی فعال در کلاس درس")

    result = TopicClusteringService(db).rebuild(cycle.id)

    assert result.clusters
    clusters = list(db.scalars(select(TopicCluster).where(TopicCluster.discovery_cycle_id == cycle.id)))
    cluster_of = {topic.id: topic.cluster_id for topic in (first, second, unrelated)}
    assert cluster_of[first.id] == cluster_of[second.id]
    assert cluster_of[first.id] != cluster_of[unrelated.id]
    assert any(cluster.member_count == 2 for cluster in clusters)


def test_score_breakdown_is_explainable(db: Session, seeded) -> None:
    cycle = _cycle(db, seeded)
    from app.models.catalog import Category

    ai = db.scalar(select(Category).where(Category.slug == "ai"))
    _add_topic(
        db,
        cycle,
        ai.id,
        "جعبه‌ابزار هوش مصنوعی در آموزش",
        urls=["https://a.com/1", "https://b.com/2", "https://c.com/3"],
    )
    _add_topic(
        db,
        cycle,
        ai.id,
        "جعبه‌ابزار هوش مصنوعی در آموزش برای کلاس درس",
        urls=["https://d.com/1", "https://e.com/2"],
    )

    TopicClusteringService(db).rebuild(cycle.id)
    cluster = db.scalar(select(TopicCluster).where(TopicCluster.discovery_cycle_id == cycle.id))
    assert cluster is not None
    breakdown = cluster.score_breakdown
    assert breakdown["member_count"] == 2
    assert breakdown["distinct_domains"] == 5
    for component in ("member_score", "source_diversity", "recency", "weights", "formula"):
        assert component in breakdown
    assert 0 <= breakdown["composite"] <= 100
    assert breakdown["composite"] == cluster.opportunity_score


def test_rebuild_is_idempotent_and_preserves_links(db: Session, seeded) -> None:
    cycle = _cycle(db, seeded)
    from app.models.catalog import Category

    ai = db.scalar(select(Category).where(Category.slug == "ai"))
    _add_topic(db, cycle, ai.id, "ارزیابی خودکار تکالیف با هوش مصنوعی")
    _add_topic(db, cycle, ai.id, "ارزیابی خودکار تکالیف با ابزارهای هوش مصنوعی")

    service = TopicClusteringService(db)
    first = service.rebuild(cycle.id)
    count_after_first = len(list(db.scalars(select(TopicCluster).where(TopicCluster.discovery_cycle_id == cycle.id))))
    second = service.rebuild(cycle.id)

    assert first.clusters and second.clusters
    count_after_second = len(list(db.scalars(select(TopicCluster).where(TopicCluster.discovery_cycle_id == cycle.id))))
    assert count_after_first == count_after_second == len(first.clusters)
    # Every member is linked after the rebuild.
    members = db.scalars(select(Topic).where(Topic.discovery_cycle_id == cycle.id)).all()
    assert all(topic.cluster_id is not None for topic in members)


def test_manual_merge_and_split(db: Session, seeded) -> None:
    cycle = _cycle(db, seeded)
    from app.models.catalog import Category

    ai = db.scalar(select(Category).where(Category.slug == "ai"))
    service = TopicClusteringService(db)
    _add_topic(db, cycle, ai.id, "موضوع الف برای آموزش")
    _add_topic(db, cycle, ai.id, "موضوع ب کاملاً متفاوت")
    result = service.rebuild(cycle.id)
    assert len(result.clusters) >= 2
    target, source = result.clusters[0], result.clusters[1]

    merged = service.merge(target.id, [source.id], actor="editor-1")
    assert merged.member_count == 2
    assert source.status == ClusterStatus.MERGED.value
    assert source.merged_into_id == target.id

    moved_topic = db.scalar(select(Topic).where(Topic.cluster_id == target.id))
    _original, new_cluster = service.split(target.id, [moved_topic.id], title="زیرمجموعه‌ی جدید", actor="editor-1")
    assert new_cluster.member_count == 1
    assert target.member_count == 1
    assert db.get(TopicCluster, source.id).merged_into_id == target.id


def test_opportunity_api_lists_and_filters(client, db: Session, seeded) -> None:
    cycle = _cycle(db, seeded)
    from app.models.catalog import Category

    ai = db.scalar(select(Category).where(Category.slug == "ai"))
    _add_topic(db, cycle, ai.id, "دستیار هوش مصنوعی کلاس درس", urls=["https://a.com/x", "https://b.com/y"])
    _add_topic(db, cycle, ai.id, "یک دستیار هوش مصنوعی برای کلاس درس", urls=["https://c.com/z"])
    TopicClusteringService(db).rebuild(cycle.id)
    # The API uses its own request session; commit so it can see the fixture.
    db.commit()

    response = client.get(f"/api/v1/cycles/{cycle.id}/opportunities")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 1
    opportunity = body["items"][0]
    assert opportunity["member_count"] == 2
    assert "score_breakdown" in opportunity
    assert opportunity["members"][0]["sources"], "source links must be preserved on members"

    by_score = client.get(f"/api/v1/cycles/{cycle.id}/opportunities?min_score=99.9")
    assert by_score.status_code == 200
    assert by_score.json()["total"] == 0


def test_pending_topics_also_cluster_but_approval_unaffected(client, db: Session, seeded) -> None:
    cycle = _cycle(db, seeded)
    from app.models.catalog import Category

    ai = db.scalar(select(Category).where(Category.slug == "ai"))
    pending = _add_topic(db, cycle, ai.id, "نامزد در انتظار بررسی", status=TopicStatus.PENDING_APPROVAL.value)
    TopicClusteringService(db).rebuild(cycle.id)
    assert pending.cluster_id is not None
    db.refresh(pending)
    assert pending.status == TopicStatus.PENDING_APPROVAL.value
