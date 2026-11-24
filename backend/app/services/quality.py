"""Deterministic quality control for generated content.

The QC layer never calls an LLM. It checks the persisted item against the
Research Brief and the channel rules so the result is reproducible and testable.
Human reviewers keep final authority.
"""

from __future__ import annotations

import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.content import ContentItem, QualityCheck
from app.models.discovery import Topic
from app.models.enums import ContentChannel, ContentItemStatus, QualityStatus, WorkflowStatus
from app.models.research import ResearchBrief
from app.models.workflow import WorkflowRun
from app.repositories.content import ContentRepository
from app.repositories.discovery import DiscoveryCycleRepository, WorkflowRunRepository
from app.repositories.research import ResearchRepository
from app.services.cancellation import ensure_not_cancelled
from app.services.content import refresh_package_statuses
from app.writers.base.validators import (
    extract_urls,
    is_valid_http_url,
    persian_letter_ratio,
    unexpected_urls,
    word_count,
)

EXAGGERATED_TERMS = (
    "تضمین",
    "صد درصد",
    "۱۰۰ درصد",
    "همیشه بهترین",
    "به‌طور کامل جایگزین",
    "بدون هیچ خطا",
)
ACADEMIC_UNSAFE_TERMS = (
    "تشخیص قطعی",
    "دوز مصرف",
    "تجویز دارو",
    "درمان بیماری",
    "بیماری روانی",
)


@dataclass
class CheckResult:
    id: str
    label: str
    status: str
    details: str | None = None


@dataclass
class QualityEvaluation:
    status: str
    checks: list[CheckResult] = field(default_factory=list)
    explanation: str | None = None
    suggested_corrections: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == QualityStatus.PASSED.value


@dataclass
class QualityCycleResult:
    cycle_id: uuid.UUID
    status: str
    passed: int = 0
    failed: int = 0
    skipped: int = 0

    def as_dict(self) -> dict[str, int | str]:
        return {
            "status": self.status,
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
        }


class QualityControlService:
    def __init__(self, db: Session, *, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.content = ContentRepository(db)
        self.research = ResearchRepository(db)
        self.cycles = DiscoveryCycleRepository(db)
        self.workflows = WorkflowRunRepository(db)

    # ------------------------------------------------------------ execution

    def run_cycle(self, cycle_id: uuid.UUID, workflow: WorkflowRun, *, force: bool = False) -> QualityCycleResult:
        if self.cycles.get(cycle_id) is None:
            raise NotFoundError("Discovery cycle not found")

        items = self.content.list_cycle_items(cycle_id)
        result = QualityCycleResult(cycle_id=cycle_id, status=WorkflowStatus.RUNNING.value)
        targets = [
            item
            for item in items
            if item.status
            in {
                ContentItemStatus.GENERATED.value,
                ContentItemStatus.QUALITY_CHECK.value,
                ContentItemStatus.REVIEW.value,
            }
            or (force and item.status not in {ContentItemStatus.APPROVED.value, ContentItemStatus.REJECTED.value})
        ]
        if not targets:
            result.status = WorkflowStatus.COMPLETED.value
            workflow.status = WorkflowStatus.COMPLETED.value
            workflow.progress = 100
            workflow.completed_at = datetime.now(UTC)
            workflow.extra_metadata = result.as_dict()
            self.db.commit()
            return result

        for index, item in enumerate(targets):
            ensure_not_cancelled(self.db, workflow.id)
            evaluation = self.evaluate_item(item)
            self.persist_evaluation(item, evaluation)
            if evaluation.passed:
                result.passed += 1
            else:
                result.failed += 1
            workflow.progress = min(95, int(95 * (index + 1) / len(targets)))
            workflow.extra_metadata = result.as_dict()
            self.db.commit()

        result.skipped = len(items) - len(targets)
        result.status = WorkflowStatus.COMPLETED.value if result.failed == 0 else WorkflowStatus.PARTIAL.value
        workflow.status = result.status
        workflow.progress = 100
        workflow.completed_at = datetime.now(UTC)
        workflow.extra_metadata = result.as_dict()
        refresh_package_statuses(self.db, cycle_id)
        self.db.commit()
        return result

    def run_item(self, item_id: uuid.UUID) -> QualityCheck:
        item = self.content.get_item(item_id)
        if item is None:
            raise NotFoundError("Content item not found")
        if item.status == ContentItemStatus.APPROVED.value:
            raise BusinessRuleError("Approved content cannot be re-checked without a new review cycle.")
        evaluation = self.evaluate_item(item)
        check = self.persist_evaluation(item, evaluation)
        refresh_package_statuses(self.db, item.discovery_cycle_id)
        self.db.commit()
        return check

    def persist_evaluation(self, item: ContentItem, evaluation: QualityEvaluation) -> QualityCheck:
        check = QualityCheck(
            content_item_id=item.id,
            status=evaluation.status,
            checks=[
                {"id": result.id, "label": result.label, "status": result.status, "details": result.details}
                for result in evaluation.checks
            ],
            explanation=evaluation.explanation,
            suggested_corrections=evaluation.suggested_corrections,
        )
        self.content.add_quality_check(check)
        item.status = ContentItemStatus.REVIEW.value if evaluation.passed else ContentItemStatus.FAILED.value
        if not evaluation.passed:
            item.error_message = evaluation.explanation
        self.db.commit()
        return check

    # ----------------------------------------------------------- evaluation

    def evaluate_item(self, item: ContentItem) -> QualityEvaluation:
        topic = item.topic
        brief = item.research_brief or self.research.latest_brief_for_topic(item.topic_id)
        checks: list[CheckResult] = []
        corrections: list[str] = []

        checks.append(self._check_category(item, topic))
        checks.append(self._check_channel(item))
        checks.append(self._check_language(item))

        text = f"{item.title or ''}\n{item.body}"
        checks.append(self._check_tone(item, topic))
        checks.append(self._check_length(item))
        checks.append(self._check_structure(item))
        checks.append(self._check_urls(text, brief))
        checks.append(self._check_research_fidelity(item, brief, text))
        checks.append(self._check_duplicates(item))
        checks.append(self._check_exaggeration(text))
        if topic and topic.category and topic.category.content_profile == "academic":
            checks.append(self._check_academic_safety(text))

        failures = [check for check in checks if check.status == QualityStatus.FAILED.value]
        if failures:
            explanation = "; ".join(f"{check.label}: {check.details or 'failed'}" for check in failures)[:4000]
            corrections = [self._correction_for(check) for check in failures]
            return QualityEvaluation(
                status=QualityStatus.FAILED.value,
                checks=checks,
                explanation=explanation,
                suggested_corrections=corrections,
            )
        return QualityEvaluation(status=QualityStatus.PASSED.value, checks=checks)

    # ---------------------------------------------------------------- checks

    @staticmethod
    def _check_category(item: ContentItem, topic: Topic | None) -> CheckResult:
        if topic is None or topic.category is None:
            return CheckResult("category", "Correct category", QualityStatus.FAILED.value, "Topic category is missing.")
        if (
            item.channel == ContentChannel.TELEGRAM.value
            and topic.category.content_profile not in {"ai", "academic"}
        ):
            return CheckResult(
                "category",
                "Correct category",
                QualityStatus.FAILED.value,
                "Telegram content must use the AI or Academic editorial profile.",
            )
        return CheckResult("category", "Correct category", QualityStatus.PASSED.value)

    @staticmethod
    def _check_channel(item: ContentItem) -> CheckResult:
        allowed = {channel.value for channel in ContentChannel}
        if item.channel not in allowed:
            return CheckResult("channel", "Correct channel", QualityStatus.FAILED.value, item.channel)
        return CheckResult("channel", "Correct channel", QualityStatus.PASSED.value)

    @staticmethod
    def _check_language(item: ContentItem) -> CheckResult:
        ratio = persian_letter_ratio(f"{item.title or ''}\n{item.body}")
        if ratio < 0.55:
            return CheckResult(
                "language",
                "Persian language",
                QualityStatus.FAILED.value,
                f"Persian letter ratio is {ratio:.2f}; at least 0.55 is required.",
            )
        return CheckResult("language", "Persian language", QualityStatus.PASSED.value)

    @staticmethod
    def _check_tone(item: ContentItem, topic: Topic | None) -> CheckResult:
        text = f"{item.title or ''}\n{item.body}"
        profile = topic.category.content_profile if topic and topic.category else ""
        if item.channel == ContentChannel.TELEGRAM.value and profile == "ai":
            markers = ("تو", "کن", "کنید")
        elif item.channel == ContentChannel.TELEGRAM.value and profile == "academic":
            markers = ("ما", "کنیم", "بیایید")
        elif item.channel == ContentChannel.INSTAGRAM_REELS.value:
            markers = ("تو", "کن", "کنیم", "کنید")
        else:
            markers = ("شما", "کنید")
        if not any(marker in text for marker in markers):
            return CheckResult(
                "tone",
                "Tone and audience address",
                QualityStatus.FAILED.value,
                "The expected audience address was not found.",
            )
        return CheckResult("tone", "Tone and audience address", QualityStatus.PASSED.value)

    @staticmethod
    def _check_length(item: ContentItem) -> CheckResult:
        body = item.body or ""
        characters = len(body)
        words = word_count(body)
        if item.channel == ContentChannel.TELEGRAM.value:
            ok = characters <= 1200
            detail = f"{characters} characters"
        elif item.channel == ContentChannel.INSTAGRAM_REELS.value:
            ok = 400 <= characters <= 3000
            detail = f"{characters} characters"
        elif item.channel == ContentChannel.BLOG.value:
            ok = 1200 <= words <= 2700
            detail = f"{words} words"
        else:
            ok = 850 <= words <= 1500
            detail = f"{words} words"
        return CheckResult(
            "length",
            "Approximate length",
            QualityStatus.PASSED.value if ok else QualityStatus.FAILED.value,
            detail,
        )

    @staticmethod
    def _check_structure(item: ContentItem) -> CheckResult:
        body = item.body or ""
        structured = item.structured_output or {}
        missing: list[str] = []
        if item.channel == ContentChannel.TELEGRAM.value:
            if item.topic and item.topic.category and item.topic.category.content_profile == "academic":
                if "چراغ مطالعه" not in body:
                    missing.append("series name")
                if "🌱" not in body:
                    missing.append("warm closing")
                if not structured.get("title_options"):
                    missing.append("title options")
            else:
                if "🎯" not in body:
                    missing.append("conclusion marker 🎯")
                if "💡" not in body and "📌" not in body:
                    missing.append("limitation marker 💡/📌")
        elif item.channel == ContentChannel.INSTAGRAM_REELS.value:
            for field_name in ("hook", "scenes", "cta", "caption", "visual_brief"):
                if not structured.get(field_name):
                    missing.append(field_name)
        elif item.channel == ContentChannel.BLOG.value:
            if "## " not in body:
                missing.append("H2 headings")
            if "### " not in body:
                missing.append("H3 headings")
            if "پرسش‌های متداول" not in body:
                missing.append("FAQ section")
            if "## منابع" not in body:
                missing.append("sources section")
        else:
            for field_name in ("hook", "presenter_intro", "promise", "sections", "cta"):
                if not structured.get(field_name):
                    missing.append(field_name)
        if missing:
            return CheckResult(
                "template",
                "Template compliance",
                QualityStatus.FAILED.value,
                "Missing required parts: " + ", ".join(missing),
            )
        return CheckResult("template", "Template compliance", QualityStatus.PASSED.value)

    @staticmethod
    def _check_urls(text: str, brief: ResearchBrief | None) -> CheckResult:
        urls = extract_urls(text)
        invalid = [url for url in urls if not is_valid_http_url(url)]
        if invalid:
            return CheckResult(
                "urls",
                "URL traceability",
                QualityStatus.FAILED.value,
                f"Invalid URLs: {invalid[:5]}",
            )
        allowed = [str(source.get("url")) for source in (brief.sources or []) if source.get("url")] if brief else []
        unexpected = unexpected_urls(urls, allowed)
        if unexpected:
            return CheckResult(
                "urls",
                "URL traceability",
                QualityStatus.FAILED.value,
                f"URLs not present in the Research Brief: {unexpected[:5]}",
            )
        return CheckResult("urls", "URL traceability", QualityStatus.PASSED.value)

    @staticmethod
    def _check_research_fidelity(item: ContentItem, brief: ResearchBrief | None, text: str) -> CheckResult:
        if brief is None:
            return CheckResult(
                "research",
                "Research fidelity",
                QualityStatus.FAILED.value,
                "No Research Brief is linked to this item.",
            )
        academic_telegram = (
            item.channel == ContentChannel.TELEGRAM.value
            and item.topic is not None
            and item.topic.category is not None
            and item.topic.category.content_profile == "academic"
        )
        if (
            brief.sources
            and not academic_telegram
            and item.channel
            in {
                ContentChannel.TELEGRAM.value,
                ContentChannel.BLOG.value,
                ContentChannel.YOUTUBE.value,
            }
        ):
            source_urls = {str(source.get("url")).rstrip("/") for source in brief.sources if source.get("url")}
            cited = {url.rstrip("/") for url in extract_urls(text)}
            if not cited & source_urls:
                return CheckResult(
                    "research",
                    "Research fidelity",
                    QualityStatus.FAILED.value,
                    "The content does not cite any supplied source URL.",
                )
        if not brief.summary or len(brief.summary) < 20:
            return CheckResult(
                "research",
                "Research fidelity",
                QualityStatus.FAILED.value,
                "The Research Brief is incomplete.",
            )
        return CheckResult("research", "Research fidelity", QualityStatus.PASSED.value)

    def _check_duplicates(self, item: ContentItem) -> CheckResult:
        previous = [
            other
            for other in self.content.list_cycle_items(item.discovery_cycle_id)
            if other.channel == item.channel and other.id != item.id and other.body
        ]
        if not previous:
            return CheckResult("duplicate", "Duplicate content", QualityStatus.PASSED.value)
        current_tokens = self._tokens(item.body)
        if not current_tokens:
            return CheckResult("duplicate", "Duplicate content", QualityStatus.PASSED.value)
        best_score = 0.0
        best_id: uuid.UUID | None = None
        for other in previous:
            other_tokens = self._tokens(other.body)
            if not other_tokens:
                continue
            score = len(current_tokens & other_tokens) / len(current_tokens | other_tokens)
            if score > best_score:
                best_score = score
                best_id = other.id
        if best_score >= 0.9:
            return CheckResult(
                "duplicate",
                "Duplicate content",
                QualityStatus.FAILED.value,
                f"Jaccard similarity {best_score:.2f} with item {best_id}.",
            )
        return CheckResult(
            "duplicate",
            "Duplicate content",
            QualityStatus.PASSED.value,
            f"Highest similarity {best_score:.2f}.",
        )

    @staticmethod
    def _check_exaggeration(text: str) -> CheckResult:
        found = [term for term in EXAGGERATED_TERMS if term in text]
        if found:
            return CheckResult(
                "claims",
                "Unsupported or exaggerated claims",
                QualityStatus.FAILED.value,
                "Found exaggerated terms: " + ", ".join(found),
            )
        return CheckResult("claims", "Unsupported or exaggerated claims", QualityStatus.PASSED.value)

    @staticmethod
    def _check_academic_safety(text: str) -> CheckResult:
        found = [term for term in ACADEMIC_UNSAFE_TERMS if term in text]
        if found:
            return CheckResult(
                "academic_safety",
                "Academic safety",
                QualityStatus.FAILED.value,
                "Found medical or diagnostic language: " + ", ".join(found),
            )
        return CheckResult("academic_safety", "Academic safety", QualityStatus.PASSED.value)

    @staticmethod
    def _tokens(text: str) -> set[str]:
        return {token for token in re.findall(r"[\w\u0600-\u06FF]+", text.casefold()) if len(token) > 1}

    @staticmethod
    def _correction_for(check: CheckResult) -> str:
        mapping = {
            "language": "Rewrite the content in natural Persian and remove unintended Latin text.",
            "tone": "Use the channel-specific audience address consistently.",
            "length": "Adjust the content length to the channel guideline.",
            "template": "Restore every required section from the channel template.",
            "urls": "Remove URLs that are not in the Research Brief and keep only valid supplied links.",
            "research": "Link the item to a complete Research Brief and cite a supplied source.",
            "duplicate": "Rewrite the item so it is materially different from other items in the channel.",
            "claims": "Remove guarantees and exaggerated claims; use supported, measured language.",
            "academic_safety": "Remove diagnostic, treatment or dosage language and keep the content educational.",
            "category": "Attach the item to the correct category.",
            "channel": "Attach the item to a supported channel.",
        }
        return mapping.get(check.id, "Review this check and correct the content.")

    # --------------------------------------------------------------- status

    def summary(self, cycle_id: uuid.UUID) -> dict[str, Any]:
        checks = self.content.list_quality_checks_for_cycle(cycle_id)
        latest: dict[uuid.UUID, QualityCheck] = {}
        for check in checks:
            latest.setdefault(check.content_item_id, check)
        counts = Counter(check.status for check in latest.values())
        dimension_failures: Counter[str] = Counter()
        for check in latest.values():
            for result in check.checks or []:
                if result.get("status") == QualityStatus.FAILED.value:
                    dimension_failures[str(result.get("id"))] += 1
        items = self.content.list_cycle_items(cycle_id)
        return {
            "cycle_id": cycle_id,
            "items": len(items),
            "checks": len(latest),
            "passed": counts.get(QualityStatus.PASSED.value, 0),
            "failed": counts.get(QualityStatus.FAILED.value, 0),
            "not_checked": max(0, len(items) - len(latest)),
            "dimension_failures": dict(dimension_failures),
        }


__all__ = ["QualityControlService", "QualityCycleResult", "QualityEvaluation"]
