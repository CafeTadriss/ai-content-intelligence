"""Model package: importing this module registers all tables on Base.metadata."""

from app.models.catalog import Category, Course, Keyword
from app.models.content import ContentItem, ContentPackage, PromptTemplate, QualityCheck
from app.models.discovery import DiscoveryCycle, Topic, TopicSource
from app.models.editorial import ContentSelection, TopicApproval
from app.models.embeddings import PublishedContent
from app.models.research import ResearchBrief, ResearchRun, ResearchSource
from app.models.settings import RuntimeSetting
from app.models.sources import (
    CategoryDiscoverySetting,
    InputSource,
    RssFeed,
    SourceDiscoveryRun,
)
from app.models.workflow import LLMUsage, WorkflowRun

__all__ = [
    "Category",
    "CategoryDiscoverySetting",
    "ContentItem",
    "ContentPackage",
    "ContentSelection",
    "Course",
    "DiscoveryCycle",
    "InputSource",
    "Keyword",
    "LLMUsage",
    "PromptTemplate",
    "PublishedContent",
    "QualityCheck",
    "ResearchBrief",
    "ResearchRun",
    "ResearchSource",
    "RssFeed",
    "RuntimeSetting",
    "SourceDiscoveryRun",
    "Topic",
    "TopicApproval",
    "TopicSource",
    "WorkflowRun",
]
