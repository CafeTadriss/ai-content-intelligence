"""Migration and idempotent seed verification."""

from __future__ import annotations

from sqlalchemy import inspect, text, func, select

from app.models.catalog import Category, Course, Keyword
from app.models.content import PromptTemplate
from app.seed import seed_all


def test_alembic_head_creates_complete_schema(db) -> None:  # noqa: ANN001
    inspector = inspect(db.get_bind())
    tables = set(inspector.get_table_names())
    expected = {
        "alembic_version",
        "categories",
        "keywords",
        "courses",
        "discovery_cycles",
        "topics",
        "topic_sources",
        "topic_approvals",
        "content_selections",
        "research_runs",
        "research_sources",
        "research_briefs",
        "content_packages",
        "content_items",
        "quality_checks",
        "prompt_templates",
        "llm_usage",
        "workflow_runs",
    }
    assert expected.issubset(tables)
    assert db.scalar(text("SELECT version_num FROM alembic_version")) is not None


def test_seed_is_idempotent_and_matches_spec_counts(db) -> None:  # noqa: ANN001
    first = seed_all(db)
    assert first.categories_created == 2
    assert first.keywords_created == 58
    assert first.courses_created == 17
    assert first.prompt_templates_created == 6

    second = seed_all(db)
    assert second.categories_created == 0
    assert second.keywords_created == 0
    assert second.courses_created == 0
    assert second.prompt_templates_created == 0
    assert second.prompt_templates_updated == 0

    assert db.scalar(select(func.count()).select_from(Category)) == 2
    assert db.scalar(select(func.count()).select_from(Keyword)) == 58
    assert db.scalar(select(func.count()).select_from(Course)) == 17
    assert db.scalar(select(func.count()).select_from(PromptTemplate)) == 6

    ai_keywords = db.scalar(
        select(func.count())
        .select_from(Keyword)
        .join(Category, Keyword.category_id == Category.id)
        .where(Category.slug == "ai")
    )
    academic_keywords = db.scalar(
        select(func.count())
        .select_from(Keyword)
        .join(Category, Keyword.category_id == Category.id)
        .where(Category.slug == "academic")
    )
    assert (ai_keywords, academic_keywords) == (31, 27)
