"""Shared pytest fixtures for the CaféTadris backend test suite."""

from __future__ import annotations

import os
from collections.abc import Iterator

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://cafetadris:cafetadris@127.0.0.1:5433/cafetadris_test",
)
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("LOG_JSON", "false")
os.environ.setdefault("DISCOVERY_REQUEST_DELAY_SECONDS", "0")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.providers.search.base import SearchResult  # noqa: E402
from tests.factories import bootstrap_approved_cycle  # noqa: E402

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
            metadata={"url": url or ""},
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


def _reset_database() -> None:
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


def pytest_configure(config) -> None:  # noqa: ANN001
    _reset_database()


def pytest_sessionfinish(session, exitstatus) -> None:  # noqa: ANN001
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
def fake_search() -> FakeSearchProvider:
    return FakeSearchProvider()


@pytest.fixture()
def fake_fetcher() -> FakeFetcher:
    return FakeFetcher()


@pytest.fixture()
def fake_extractor() -> FakeExtractor:
    return FakeExtractor()
