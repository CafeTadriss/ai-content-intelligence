"""Domain enumerations shared by models, schemas and services.

Values are stored as strings in PostgreSQL to keep migrations simple and
explicit. Application services are responsible for validating transitions.
"""

from __future__ import annotations

from enum import Enum


class DiscoveryCycleStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TopicStatus(str, Enum):
    DISCOVERED = "discovered"
    PROCESSED = "processed"
    SCORED = "scored"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"
    DEFERRED = "deferred"


class ApprovalDecision(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"
    DEFERRED = "deferred"


class SelectionType(str, Enum):
    REELS = "reels"
    LONG_FORM = "long_form"


class LongFormSuitability(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ResearchRunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class ExtractionStatus(str, Enum):
    PENDING = "pending"
    EXTRACTED = "extracted"
    FAILED = "failed"
    SKIPPED = "skipped"


class ContentChannel(str, Enum):
    TELEGRAM = "telegram"
    INSTAGRAM_REELS = "instagram_reels"
    BLOG = "blog"
    YOUTUBE = "youtube"


class ContentPackageStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class ContentItemStatus(str, Enum):
    PENDING = "pending"
    GENERATING = "generating"
    GENERATED = "generated"
    QUALITY_CHECK = "quality_check"
    REVIEW = "review"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"


class QualityStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"


class WorkflowType(str, Enum):
    DISCOVERY = "discovery"
    RESEARCH = "research"
    CONTENT_GENERATION = "content_generation"
    QUALITY_CHECK = "quality_check"


class WorkflowStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ContentReviewDecision(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"


class SourceType(str, Enum):
    WEB = "web"
    YOUTUBE = "youtube"
    TEXT = "text"
    PDF = "pdf"
    RSS = "rss"


class InputMethod(str, Enum):
    MANUAL = "manual"
    AUTOMATED = "automated"


class SourceProcessingStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success"
    FAILED = "failed"
    NO_EXTRACTABLE_TEXT = "no_extractable_text"
    UNAVAILABLE = "unavailable"
    DUPLICATE = "duplicate"


class DiscoveryMethod(str, Enum):
    LATEST = "latest"
    POPULAR = "popular"
    WEB_SEARCH = "web_search"
    RSS = "rss"


class DiscoveryTrigger(str, Enum):
    MANUAL = "manual"
    SCHEDULED = "scheduled"


class SourceDiscoveryRunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class ClusterStatus(str, Enum):
    ACTIVE = "active"
    MERGED = "merged"
    ARCHIVED = "archived"


class VisualBriefStatus(str, Enum):
    DRAFT = "draft"
    PROMPT_READY = "prompt_ready"
    PROMPT_APPROVED = "prompt_approved"
    GENERATED = "generated"
    UPLOADED = "uploaded"
    SELECTED = "selected"
    REJECTED = "rejected"


class ImageAssetSource(str, Enum):
    GENERATED = "generated"
    MANUAL_UPLOAD = "manual_upload"


class PublicationStatus(str, Enum):
    UNPUBLISHED = "unpublished"
    EXPORT_READY = "export_ready"
    PUBLISHED = "published"
    PUBLISH_FAILED = "publish_failed"


class UserRole(str, Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    REVIEWER = "reviewer"
    VIEWER = "viewer"
