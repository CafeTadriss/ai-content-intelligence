"""Test data builders for fast, deterministic integration tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.catalog import Category
from app.models.discovery import DiscoveryCycle, Topic, TopicSource
from app.models.editorial import ContentSelection, TopicApproval
from app.models.enums import (
    ApprovalDecision,
    ContentPackageStatus,
    DiscoveryCycleStatus,
    ResearchRunStatus,
    SelectionType,
    TopicStatus,
)
from app.models.research import ResearchBrief, ResearchRun
from app.services.topic_processing import normalize_title
from sqlalchemy import select


@dataclass
class ApprovedCycle:
    cycle: DiscoveryCycle
    ai_topics: list[Topic]
    academic_topics: list[Topic]
    reels: list[ContentSelection]
    long_form: list[ContentSelection]

    @property
    def approved(self) -> list[Topic]:
        return [*self.ai_topics, *self.academic_topics]


def _category(db: Session, slug: str) -> Category:
    category = db.scalar(select(Category).where(Category.slug == slug))
    if category is None:
        raise RuntimeError(f"Seed the '{slug}' category before building an approved cycle")
    return category


def _topic(db: Session, cycle: DiscoveryCycle, category: Category, title: str, score: float) -> Topic:
    topic = Topic(
        discovery_cycle_id=cycle.id,
        category_id=category.id,
        title=title,
        normalized_title=normalize_title(title),
        description=f"توضیح آزمایشی برای {title}.",
        source_metadata={"provider": "fake"},
        scores={
            "trend": score,
            "relevance": score,
            "educational_value": score,
            "audience_interest": score,
            "course_relevance": score,
        },
        overall_score=score,
        recommendation_reason=f"{title} برای مخاطب کافه‌تدریس مرتبط و قابل ارائه است.",
        content_angle=f"یک راهنمای عملی و کوتاه درباره‌ی {title}.",
        long_form_suitability="high",
        long_form_score=score,
        status=TopicStatus.APPROVED.value,
    )
    db.add(topic)
    db.flush()
    db.add(
        TopicSource(
            topic_id=topic.id,
            url=f"https://example.com/discovery/{topic.id}",
            title=title,
            snippet=f"منبع کشف‌شده برای {title}.",
            provider="fake",
            source_metadata={},
        )
    )
    return topic


def _brief(db: Session, topic: Topic) -> ResearchBrief:
    run = ResearchRun(
        topic_id=topic.id,
        status=ResearchRunStatus.COMPLETED.value,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        extra_metadata={"fixture": True},
    )
    db.add(run)
    db.flush()
    url = f"https://example.com/research/{topic.id}"
    source = {
        "index": 1,
        "title": f"منبع پژوهشی {topic.title}",
        "url": url,
        "quality": "high",
        "quality_score": 90,
        "extraction_status": "extracted",
    }
    brief = ResearchBrief(
        topic_id=topic.id,
        research_run_id=run.id,
        version=1,
        summary=(
            f"منابع ارائه‌شده درباره‌ی {topic.title} توضیح می‌دهند که این موضوع برای مخاطب "
            "کافه‌تدریس کاربردی است و می‌توان آن را با یک تمرین کوچک شروع کرد."
        ),
        why_matters=(
            f"{topic.title} به یک مهارت کاربردی در برنامه‌ی تحریریه‌ی کافه‌تدریس وصل می‌شود."
        ),
        key_facts=[
            {
                "statement": f"منبع شماره‌ی ۱ درباره‌ی {topic.title} اطلاعات پایه‌ای ارائه می‌کند.",
                "source_indexes": [1],
            },
            {
                "statement": f"منبع شماره‌ی ۱ بر جنبه‌ی کاربردی {topic.title} تأکید دارد.",
                "source_indexes": [1],
            },
        ],
        claims=[
            {
                "statement": f"منابع، ارتباط {topic.title} با نیاز مخاطب را نشان می‌دهند.",
                "source_indexes": [1],
            }
        ],
        evidence=[
            {
                "statement": f"شواهد منبع نشان می‌دهد که {topic.title} را باید با یک تمرین کوچک شروع کرد.",
                "source_indexes": [1],
            }
        ],
        examples=[f"یک مثال عملی برای {topic.title}: یک کار مشخص و یک معیار ساده."],
        statistics=[],
        audience_questions=[
            f"{topic.title} چیست و چرا اهمیت دارد؟",
            f"چطور می‌توان {topic.title} را در عمل شروع کرد؟",
        ],
        content_angle=f"یک راهنمای عملی و کوتاه درباره‌ی {topic.title}.",
        course_reference=None,
        sources=[source],
        structured_data={
            "suggested_cta": "یک قدم کوچک در همین هفته بردارید و نتیجه را یادداشت کنید.",
            "evidence_mode": "extracted",
            "prompt_name": "research_brief",
            "prompt_version": 1,
        },
    )
    db.add(brief)
    db.flush()
    return brief


def bootstrap_approved_cycle(db: Session) -> ApprovedCycle:
    ai = _category(db, "ai")
    academic = _category(db, "academic")
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.COMPLETED.value,
        target_ai_count=30,
        target_academic_count=30,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        extra_metadata={"fixture": True},
    )
    db.add(cycle)
    db.flush()

    ai_topics = [
        _topic(db, cycle, ai, f"موضوع هوش مصنوعی شماره‌ی {index}", 90.0 - index)
        for index in range(1, 16)
    ]
    academic_topics = [
        _topic(db, cycle, academic, f"روش مطالعه‌ی شماره‌ی {index}", 88.0 - index)
        for index in range(1, 16)
    ]

    # Pending candidates keep the 60-candidate discovery picture realistic.
    for index in range(1, 16):
        pending = _topic(db, cycle, ai, f"نامزد تأییدنشده‌ی هوش مصنوعی {index}", 50.0)
        pending.status = TopicStatus.PENDING_APPROVAL.value
    for index in range(1, 16):
        pending = _topic(db, cycle, academic, f"نامزد تأییدنشده‌ی تحصیلی {index}", 50.0)
        pending.status = TopicStatus.PENDING_APPROVAL.value

    for topic in [*ai_topics, *academic_topics]:
        db.add(
            TopicApproval(
                topic_id=topic.id,
                decision=ApprovalDecision.APPROVED.value,
                reviewer_id="fixture-reviewer",
                review_note="approved in fixture",
                reviewed_at=datetime.now(UTC),
            )
        )
        _brief(db, topic)

    reels = []
    for topic in [*ai_topics[:7], *academic_topics[:7]]:
        reels.append(
            ContentSelection(
                topic_id=topic.id,
                discovery_cycle_id=cycle.id,
                selection_type=SelectionType.REELS.value,
                category_id=topic.category_id,
                is_submitted=True,
                selected_at=datetime.now(UTC),
            )
        )
    long_form = []
    for topic in [*ai_topics[7:14], *academic_topics[7:14]]:
        long_form.append(
            ContentSelection(
                topic_id=topic.id,
                discovery_cycle_id=cycle.id,
                selection_type=SelectionType.LONG_FORM.value,
                category_id=topic.category_id,
                is_submitted=True,
                selected_at=datetime.now(UTC),
            )
        )
    db.add_all([*reels, *long_form])
    db.commit()
    return ApprovedCycle(
        cycle=cycle,
        ai_topics=ai_topics,
        academic_topics=academic_topics,
        reels=reels,
        long_form=long_form,
    )


__all__ = ["ApprovedCycle", "bootstrap_approved_cycle"]
