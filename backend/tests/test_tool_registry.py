"""Phase 4: unified tool registry and structured execution logging.

Acceptance targets:
* every external call in a discovery + research run produces one
  ``tool_executions`` row with workflow/cycle/topic attribution;
* secrets are never stored (redaction is structural, not caller discipline);
* MCP tools keep their stable names and log through the same registry.
"""

from __future__ import annotations

import pytest
from fastmcp import Client
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.discovery import DiscoveryCycle
from app.models.enums import DiscoveryCycleStatus, WorkflowStatus, WorkflowType
from app.models.sources import RssFeed
from app.models.tools import ToolExecution
from app.models.workflow import WorkflowRun
from app.tools.executions import ToolContext, ToolExecutionLogger, redact
from app.tools.registry import get_tool, list_tools
from tests.factories import bootstrap_approved_cycle

# --------------------------------------------------------------------- registry


def test_registry_declares_every_cycle_tool() -> None:
    keys = {spec.key for spec in list_tools()}
    assert {
        "web_search",
        "youtube_search",
        "youtube_lookup",
        "rss_fetch",
        "web_fetch",
        "content_extract",
        "llm_generate",
    } <= keys
    assert get_tool("web_search") is not None
    assert get_tool("web_search").area == "discovery"
    assert get_tool("youtube_search").requires_config == "YOUTUBE_API_KEY"
    # as_dict is the API contract for GET /tools
    payload = get_tool("web_search").as_dict()
    assert payload["key"] == "web_search" and payload["title"]


def test_redact_removes_secret_looking_keys_and_bounds_values() -> None:
    payload = redact(
        {
            "query": "x" * 500,
            "api_key": "tvly-super-secret",
            "Authorization": "Bearer abc",
            "nested": {"password": "hunter2", "results": list(range(50))},
        }
    )
    assert payload["api_key"] == "[redacted]"
    assert payload["Authorization"] == "[redacted]"
    assert payload["nested"]["password"] == "[redacted]"
    assert len(payload["query"]) == 200
    assert len(payload["nested"]["results"]) == 10


# ---------------------------------------------------------------- logger basics


def test_logger_records_success_and_failure_with_attribution(db: Session, seeded) -> None:
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.RUNNING.value,
        target_ai_count=1,
        target_academic_count=0,
        category_targets={},
    )
    workflow = WorkflowRun(
        workflow_type=WorkflowType.DISCOVERY.value,
        discovery_cycle_id=cycle.id,
        status=WorkflowStatus.RUNNING.value,
    )
    db.add(workflow)
    db.commit()

    logger = ToolExecutionLogger()
    context = ToolContext(
        workflow_run_id=str(workflow.id),
        discovery_cycle_id=str(cycle.id),
        agent="discovery",
    )

    def _ok() -> list[str]:
        return ["a", "b"]

    def _boom() -> None:
        raise RuntimeError("provider exploded")

    result = logger.execute(
        "web_search",
        _ok,
        context=context,
        provider="tavily",
        input_summary={"query": "هوش مصنوعی"},
        output_summary=lambda items: {"results": len(items)},
    )
    assert result == ["a", "b"]

    with pytest.raises(RuntimeError):
        logger.execute(
            "web_fetch",
            _boom,
            context=context,
            input_summary={"url": "https://example.com/x"},
        )

    rows = list(
        db.scalars(
            select(ToolExecution)
            .order_by(ToolExecution.created_at)
            .where(ToolExecution.tool.in_(["web_search", "web_fetch"]))
        )
    )
    assert [row.status for row in rows] == ["success", "failed"]
    success, failed = rows
    assert success.tool == "web_search"
    assert success.provider == "tavily"
    assert success.agent == "discovery"
    assert success.workflow_run_id == workflow.id
    assert success.discovery_cycle_id == cycle.id
    assert success.duration_ms is not None and success.duration_ms >= 0
    assert success.output_summary == {"results": 2}
    assert failed.tool == "web_fetch"
    assert failed.error == "provider exploded"
    assert failed.output_summary == {}


def test_execute_reraises_the_original_exception() -> None:
    class Boom(Exception):
        pass

    with pytest.raises(Boom):
        ToolExecutionLogger().execute("rss_fetch", lambda: (_ for _ in ()).throw(Boom("feed down")))


# ------------------------------------------------- cycle integration (discovery)


class FakeSearch:
    name = "fake"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list:
        from app.providers.search.base import SearchResult

        self.calls.append(query)
        return [
            SearchResult(
                title=f"نتیجه {query}",
                url=f"https://example.com/{abs(hash(query)) % 100000}",
                snippet="خلاصه",
                provider="fake",
                metadata={"search_provider": "fake"},
            )
        ]


def _cycle_with_keyword(db: Session):
    from app.models.catalog import Category, Keyword

    category = db.scalar(select(Category).where(Category.slug == "ai"))
    assert category is not None
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.RUNNING.value,
        target_ai_count=1,
        target_academic_count=0,
        category_targets={category.slug: 1},
    )
    db.add(cycle)
    keyword = Keyword(
        category_id=category.id,
        keyword="هوش مصنوعی",
        language="fa",
        target_source="duckduckgo",
        is_active=True,
    )
    db.add(keyword)
    db.commit()
    return cycle, keyword


def test_discovery_run_logs_one_row_per_search_call(db: Session, seeded) -> None:
    from app.services.discovery import DiscoveryService

    cycle, _keyword = _cycle_with_keyword(db)
    provider = FakeSearch()
    workflow = WorkflowRun(
        workflow_type=WorkflowType.DISCOVERY.value,
        discovery_cycle_id=cycle.id,
        status=WorkflowStatus.RUNNING.value,
    )
    db.add(workflow)
    db.commit()

    service = DiscoveryService(db, provider, sleep_between_queries=False)
    service.execute(workflow)

    rows = list(
        db.scalars(
            select(ToolExecution)
            .where(ToolExecution.discovery_cycle_id == cycle.id)
            .order_by(ToolExecution.created_at)
        )
    )
    assert len(rows) == len(provider.calls) >= 1
    for row in rows:
        assert row.tool == "web_search"
        assert row.agent == "discovery"
        assert row.status == "success"
        assert row.workflow_run_id == workflow.id
        assert row.provider == "fake"
        assert row.input_summary["query"]


# ------------------------------------------------- cycle integration (research)


def test_research_gather_logs_rss_fetch_with_topic_attribution(db: Session, seeded) -> None:
    from tests.test_phase1_research_sources import FakeFeedReader

    cycle_bundle = bootstrap_approved_cycle(db)
    topic = cycle_bundle.ai_topics[0]
    feed = RssFeed(
        category_id=topic.category_id,
        feed_url="https://feeds.example.com/ai.xml",
        source_name="منبع فید آزمایشی",
        enabled=True,
        max_items=20,
    )
    db.add(feed)
    workflow = WorkflowRun(
        workflow_type=WorkflowType.RESEARCH.value,
        discovery_cycle_id=cycle_bundle.cycle.id,
        status=WorkflowStatus.RUNNING.value,
    )
    db.add(workflow)
    db.commit()

    items = [
        type(
            "FeedItem",
            (),
            {
                "title": "مقاله",
                "link": f"https://example.com/feed-item-{index}",
                "summary": "هوش مصنوعی",
                "published_at": None,
            },
        )()
        for index in range(3)
    ]
    _service(db, feed_reader=FakeFeedReader(items))._gather_candidates(topic, workflow=workflow)

    row = db.scalar(
        select(ToolExecution).where(
            ToolExecution.tool == "rss_fetch", ToolExecution.topic_id == topic.id
        )
    )
    assert row is not None
    assert row.agent == "research"
    assert row.status == "success"
    assert row.input_summary["feed_url"].startswith("https://")
    assert row.workflow_run_id == workflow.id


def _service(db: Session, **kwargs):  # type: ignore[no-untyped-def]
    from app.core.config import get_settings
    from app.providers.llm.mock import MockLLMProvider
    from app.services.research import ResearchService

    return ResearchService(
        db,
        search_provider=FakeSearch(),
        llm_provider=MockLLMProvider(get_settings()),
        sleep_between_queries=False,
        **kwargs,
    )


# ------------------------------------------------------------------------ MCP


@pytest.mark.asyncio
async def test_mcp_tool_names_are_stable() -> None:
    from app.mcp.server import mcp

    async with Client(mcp) as client:
        tools = await client.list_tools()
    assert [tool.name for tool in tools] == [
        "search_web",
        "search_youtube",
        "lookup_youtube",
        "fetch_rss",
        "add_input_source",
    ]


@pytest.mark.asyncio
async def test_mcp_call_is_logged_without_network(db: Session, seeded) -> None:
    """An invalid YouTube URL fails before any network call and is logged."""
    from app.mcp.server import mcp

    async with Client(mcp) as client:
        result = await client.call_tool("lookup_youtube", {"url": "not-a-youtube-url"})
    payload = result.data
    assert payload["provider"] == "unavailable"

    row = db.scalar(select(ToolExecution).where(ToolExecution.tool == "youtube_lookup"))
    assert row is not None
    assert row.status == "failed"
    assert row.agent == "mcp"
    assert row.input_summary["url"] == "not-a-youtube-url"


# ------------------------------------------------------------------------ API


def test_tools_api_lists_registry_and_executions(client, db: Session, seeded) -> None:
    logger = ToolExecutionLogger()
    logger.record(
        tool="web_search",
        provider="tavily",
        context=ToolContext(agent="discovery"),
        input_summary={"query": "q"},
        output_summary={"results": 1},
    )
    logger.record(
        tool="web_fetch",
        provider="safe_http",
        context=ToolContext(agent="research"),
        error="boom",
        status="failed",
    )

    listing = client.get("/api/v1/tools")
    assert listing.status_code == 200, listing.text
    keys = {item["key"] for item in listing.json()}
    assert "web_search" in keys
    web_search_row = next(item for item in listing.json() if item["key"] == "web_search")
    assert web_search_row["configured"] is True  # no required config for search
    youtube_row = next(item for item in listing.json() if item["key"] == "youtube_search")
    assert youtube_row["configured"] is False  # suite forces YOUTUBE_API_KEY empty

    executions = client.get("/api/v1/tools/executions", params={"tool": "web_search"})
    assert executions.status_code == 200, executions.text
    payload = executions.json()
    assert payload["total"] == 1
    assert payload["items"][0]["provider"] == "tavily"
    assert payload["items"][0]["input_summary"]["query"] == "q"

    failed = client.get("/api/v1/tools/executions", params={"status": "failed"})
    assert failed.status_code == 200
    assert failed.json()["items"][0]["tool"] == "web_fetch"
    assert failed.json()["items"][0]["error"] == "boom"
