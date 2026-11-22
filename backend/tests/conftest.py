"""Shared pytest fixtures for the CaféTadris backend test suite.

The suite drops and recreates the ``public`` schema, so it must only ever run
against an isolated test database. ``_assert_test_database`` below is a hard
guard: if ``DATABASE_URL`` does not name a database ending in ``_test`` the
whole run is aborted before any destructive statement executes, protecting the
developer database.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from urllib.parse import urlsplit

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://cafetadris:change-me@127.0.0.1:5433/cafetadris_test",
)
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("LOG_JSON", "false")
os.environ.setdefault("DISCOVERY_REQUEST_DELAY_SECONDS", "0")
# The repo-root .env may carry a real YOUTUBE_API_KEY for manual live runs.
# The suite must never call the network, and a process-env value beats the
# .env file in pydantic-settings, so force it empty here. The same applies to
# the image-provider variables (IMAGE_*), whose presence would otherwise turn
# the "no provider configured" tests into real HTTP calls.
os.environ["YOUTUBE_API_KEY"] = ""
os.environ["IMAGE_API_KEY"] = ""
os.environ["IMAGE_PROVIDER_BASE_URL"] = ""
os.environ["IMAGE_MODEL_NAME"] = ""

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.providers.search.base import SearchResult
from tests.factories import bootstrap_approved_cycle

get_settings.cache_clear()


FACETS = (
    "مقدمه و تعریف",
    "کاربرد در کار روزمره",
    "ابزارها و محدودیت‌ها",
    "برنامه‌ی تمرین هفتگی",
    "اشتباه‌های رایج",
    "مثال برای مبتدی‌ها",
    "سنجش نتیجه",
    "نکته‌های پیشرفته",
    "تجربه‌ی کاربران",
    "چک‌لیست شروع",
    "مقایسه‌ی روش‌ها",
    "پرسش‌های پرتکرار",
    "مسیر یادگیری",
    "کاربرد در تیم",
    "جمع‌بندی عملی",
)


class FakeSearchProvider:
    name = "fake"

    def __init__(self, result_count: int = 5) -> None:
        self.result_count = result_count

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        count = min(max_results, self.result_count)
        safe = "".join(character if character.isalnum() else "-" for character in query).strip("-").lower()
        offset = sum(ord(character) for character in query)
        return [
            SearchResult(
                title=f"{query}: {FACETS[(offset + index) % len(FACETS)]}",
                url=f"https://example.com/{safe}/{index}",
                snippet=(
                    f"منبع آزمایشی درباره‌ی {query} و {FACETS[(offset + index) % len(FACETS)]} که "
                    "توضیح می‌دهد چگونه می‌توان این موضوع را با یک تمرین کوچک و بازبینی منظم شروع کرد."
                ),
                provider="fake",
                metadata={"index": index},
            )
            for index in range(1, count + 1)
        ]


class FakeExtractor:
    def extract(self, html: str, *, url: str | None = None):
        from app.providers.extraction.base import ExtractionResult

        return ExtractionResult(
            success=True,
            text=(
                "این صفحه‌ی آزمایشی درباره‌ی موضوع توضیح می‌دهد که یک تمرین کوچک، "
                "معیار روشن و بازبینی منظم می‌تواند نتیجه را قابل اندازه‌گیری کند. "
                "متن آزمایشی برای بررسی استخراج و ساخت خلاصه‌ی پژوهش استفاده می‌شود."
            ),
            title="منبع آزمایشی",
            method="fake",
        )


class FakeFetcher:
    def fetch(self, url: str):
        from app.providers.fetch.safe_http import FetchResult

        text = "<html><body><p>محتوای آزمایشی</p></body></html>"
        return FetchResult(
            url=url,
            final_url=url,
            status_code=200,
            content_type="text/html",
            text=text,
            size_bytes=len(text),
            metadata={},
        )


def _assert_test_database() -> None:
    """Abort unless DATABASE_URL targets an isolated ``*_test`` database.

    This runs before any schema reset so a misconfigured environment can never
    wipe a real development or production database.
    """
    database_url = os.environ["DATABASE_URL"]
    # Strip the SQLAlchemy driver suffix (e.g. "postgresql+psycopg") so urlsplit
    # can parse the remaining URL normally.
    normalized = database_url.replace("+psycopg", "")
    database_name = urlsplit(normalized).path.lstrip("/")
    if not database_name.endswith("_test"):
        raise RuntimeError(
            "Refusing to run destructive tests against non-test database "
            f"'{database_name}'. Set DATABASE_URL to a database whose name ends with '_test'."
        )


def _reset_database() -> None:
    _assert_test_database()
    engine.dispose()
    with engine.connect() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
        connection.commit()
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine.dispose()


def _truncate_database() -> None:
    tables = ", ".join(f'"{table.name}"' for table in reversed(Base.metadata.sorted_tables))
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE TABLE {tables} RESTART IDENTITY CASCADE"))


def pytest_configure(config) -> None:
    _reset_database()


def pytest_sessionfinish(session, exitstatus) -> None:
    engine.dispose()


import pytest  # noqa: E402


@pytest.fixture()
def db() -> Iterator[Session]:
    _truncate_database()
    with SessionLocal() as session:
        yield session
        session.rollback()


@pytest.fixture()
def seeded(db: Session):
    from app.seed import seed_all

    return seed_all(db)


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def approved_cycle(db: Session, seeded):
    return bootstrap_approved_cycle(db)


@pytest.fixture()
def generated_content_item(db: Session, approved_cycle):
    """One fully generated content item, produced the same way production does.

    Phase 1 tests need a real item (with topic + research brief provenance)
    without paying for the complete 72-item cycle in every test.
    """

    from app.models.content import ContentItem
    from app.models.enums import ContentChannel, WorkflowStatus
    from app.models.workflow import WorkflowRun
    from app.providers.llm.mock import MockLLMProvider
    from app.repositories.research import ResearchRepository
    from app.services.content import ContentGenerationService, ContentTask

    topic = approved_cycle.ai_topics[0]
    brief = ResearchRepository(db).latest_brief_for_topic(topic.id)
    assert brief is not None, "the approved-cycle fixture must include a research brief"

    workflow = WorkflowRun(
        workflow_type="content_generation",
        discovery_cycle_id=approved_cycle.cycle.id,
        status=WorkflowStatus.RUNNING.value,
        progress=0,
        extra_metadata={"fixture": True},
    )
    db.add(workflow)
    db.commit()

    service = ContentGenerationService(db, llm_provider=MockLLMProvider())
    result = service.generate_task(
        approved_cycle.cycle.id,
        ContentTask(topic=topic, channel=ContentChannel.TELEGRAM, brief=brief),
        workflow=workflow,
    )
    assert result.item_id is not None
    db.expire_all()
    item = db.get(ContentItem, result.item_id)
    assert item is not None
    return item


@pytest.fixture()
def fake_search() -> FakeSearchProvider:
    return FakeSearchProvider()


@pytest.fixture()
def fake_fetcher() -> FakeFetcher:
    return FakeFetcher()


@pytest.fixture()
def fake_extractor() -> FakeExtractor:
    return FakeExtractor()
