"""Model package: importing this module registers all tables on Base.metadata."""

from app.models.automation import AutomationPolicy
from app.models.blog import BlogArticle
from app.models.catalog import Category, Course, Keyword
from app.models.content import ContentItem, ContentPackage, PromptTemplate, QualityCheck
from app.models.discovery import DiscoveryCycle, Topic, TopicSource
from app.models.editorial import ContentSelection, TopicApproval
from app.models.embeddings import PublishedContent
from app.models.intelligence import (
    AuditEvent,
    ContentPlan,
    ContentRevision,
    ImageAsset,
    ImageGuideline,
    ImageProviderConfig,
    TopicCluster,
    User,
    UserCategory,
    VisualBrief,
)
from app.models.notifications import Notification
from app.models.publishing import PublishingAttempt, PublishingJob, PublishingPolicy, TelegramMessage
from app.models.research import ResearchBrief, ResearchRun, ResearchSource
from app.models.settings import RuntimeSetting
from app.models.sources import (
    CategoryDiscoverySetting,
    InputSource,
    InputSubmission,
    InputSubmissionItem,
    RssFeed,
    SourceCacheEntry,
    SourceDiscoveryRun,
)
from app.models.tools import ToolExecution
from app.models.workflow import LLMUsage, WorkflowRun

__all__ = [
    "AuditEvent",
    "AutomationPolicy",
    "BlogArticle",
    "Category",
    "CategoryDiscoverySetting",
    "ContentItem",
    "ContentPackage",
    "ContentPlan",
    "ContentRevision",
    "ContentSelection",
    "Course",
    "DiscoveryCycle",
    "ImageAsset",
    "ImageGuideline",
    "ImageProviderConfig",
    "InputSource",
    "InputSubmission",
    "InputSubmissionItem",
    "Keyword",
    "LLMUsage",
    "Notification",
    "PromptTemplate",
    "PublishedContent",
    "PublishingAttempt",
    "PublishingJob",
    "PublishingPolicy",
    "QualityCheck",
    "ResearchBrief",
    "ResearchRun",
    "ResearchSource",
    "RssFeed",
    "RuntimeSetting",
    "SourceCacheEntry",
    "SourceDiscoveryRun",
    "TelegramMessage",
    "ToolExecution",
    "Topic",
    "TopicApproval",
    "TopicCluster",
    "TopicSource",
    "User",
    "UserCategory",
    "VisualBrief",
    "WorkflowRun",
]
