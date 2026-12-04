"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-based application settings.

    All sensitive values come from the environment; nothing is hardcoded.
    """

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "CafeTadris Content Intelligence"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_json: bool = True

    database_url: str = "postgresql+psycopg://cafetadris:cafetadris@localhost:5432/cafetadris"
    database_pool_size: int = 5
    database_max_overflow: int = 10
    database_echo: bool = False

    cors_origins: str = "http://localhost:3000"

    # Discovery
    # ``discovery_provider`` is the legacy label used by keyword target sources.
    # Actual search selection is driven by the ``search_*`` settings below.
    discovery_provider: Literal["duckduckgo", "tavily"] = "duckduckgo"
    discovery_results_per_keyword: int = 5
    discovery_target_ai: int = 30
    discovery_target_academic: int = 30
    discovery_request_delay_seconds: float = 0.8
    discovery_max_queries_per_category: int = 40

    # Search provider
    search_timeout_seconds: float = 15.0
    search_region: str = "wt-wt"
    search_safesearch: str = "moderate"

    # Search strategy: Tavily is the primary provider, DuckDuckGo the fallback.
    # Providers are never called in parallel: the fallback only runs after the
    # primary fails, returns nothing, or the per-run credit budget is spent.
    # The API key is secret and must never be logged or returned by an endpoint.
    tavily_api_key: SecretStr | None = None
    tavily_base_url: str = "https://api.tavily.com"
    tavily_timeout_seconds: float = 20.0
    tavily_search_depth: Literal["basic", "advanced"] = "basic"
    search_primary_provider: Literal["tavily", "duckduckgo"] = "tavily"
    search_fallback_provider: Literal["tavily", "duckduckgo", "none"] = "duckduckgo"
    search_provider_strategy: Literal["primary_then_fallback", "primary_only"] = "primary_then_fallback"
    search_max_credits_per_run: int = 20

    # YouTube (the API key is secret and must never be logged or returned)
    youtube_api_key: SecretStr | None = None
    youtube_api_base_url: str = "https://www.googleapis.com/youtube/v3"
    youtube_oembed_url: str = "https://www.youtube.com/oembed"
    youtube_oembed_fallback: bool = True
    youtube_timeout_seconds: float = 20.0

    # Automated discovery
    youtube_daily_quota_units: int = 10_000
    youtube_max_search_calls_per_run: int = 5
    web_discovery_max_queries_per_run: int = 10
    web_discovery_enrich_limit: int = 5
    discovery_scheduler_enabled: bool = False
    discovery_scheduler_tick_seconds: int = 300
    discovery_active_run_timeout_hours: int = 6

    # Proxy support (optional — when empty, requests go direct with verify=True)
    llm_proxy_url: str = ""
    youtube_proxy_url: str = ""
    search_proxy_url: str = ""

    # RSS ingestion
    rss_user_agent: str = "CafeTadrisFeedBot/1.0 (+https://cafetadris.com)"

    # Manual input limits
    input_text_max_chars: int = 100_000
    input_text_batch_limit: int = 50
    input_pdf_max_bytes: int = 20_971_520
    input_pdf_max_pages: int = 300
    input_store_raw_html: bool = False
    input_web_max_text_chars: int = 200_000

    # Local file storage for uploaded PDFs and optionally raw HTML
    storage_backend: Literal["local"] = "local"
    storage_root: str = "var/storage"

    # Visual production
    # Manual uploads are first-class; these limits bound what can be stored.
    image_upload_max_bytes: int = 10_485_760  # 10 MiB
    image_allowed_upload_types: str = "image/png,image/jpeg,image/webp"
    image_http_timeout_seconds: float = 120.0

    # Vector duplicate detection (pgvector)
    embedding_provider: Literal["auto", "local", "openai"] = "auto"
    embedding_model: str = "text-embedding-3-small"
    embedding_api_key: SecretStr | None = None
    embedding_base_url: str = ""
    embedding_dimensions: int = 1536
    duplicate_similarity_threshold: float = 0.86
    duplicate_title_overlap_threshold: float = 0.6
    duplicate_angle_overlap_threshold: float = 0.45
    duplicate_max_results: int = 5
    vector_loader_file: str = "data/ai.json"

    # Research + safe fetching
    #
    # Candidate gathering priority: the topic's own discovery sources, then the
    # category's RSS feeds (up to ``research_rss_sources_per_topic``), then
    # YouTube search (up to ``research_youtube_sources_per_topic``, only with
    # an API key), then the general web search. ``research_sources_per_topic``
    # caps the total so downstream fetch/extraction cost stays bounded.
    research_sources_per_topic: int = 5
    research_rss_sources_per_topic: int = 3
    research_youtube_sources_per_topic: int = 3
    research_max_source_chars: int = 15_000
    research_search_results_per_query: int = 5
    research_min_extracted_sources: int = 1
    research_min_independent_sources: int = 3
    research_require_extracted_source: bool = False
    research_prompt_max_chars: int = 24_000
    # Output budget for the research brief. The contract caps the brief at
    # roughly 24 statements of 400 characters; even the worst-case maximum
    # (~19k characters, tokenised pessimistically at 3 chars/token) fits in
    # 8000 tokens, whereas the old hardcoded 2500 truncated mid-JSON and failed
    # the whole run (verified against live runs: finish_reason=length).
    research_brief_max_output_tokens: int = 8000
    # Shared extraction cache: reuse one fetched page across research runs.
    # A miss or an expired row simply re-fetches, so the cache never becomes
    # an authority. Raw HTML is not stored, only extracted text.
    source_cache_enabled: bool = True
    source_cache_ttl_days: int = 30
    fetch_timeout_seconds: float = 15.0
    fetch_max_bytes: int = 2_000_000
    fetch_max_redirects: int = 5
    fetch_allowed_ports: str = "80,443"
    fetch_user_agent: str = "CafeTadrisResearchBot/1.0 (+https://cafetadris.com)"
    fetch_allowed_content_types: str = "text/html,text/plain,application/xhtml+xml"

    # LLM
    llm_provider: Literal["mock", "openai_compatible"] = "mock"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr | None = None
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.4
    llm_timeout_seconds: float = 120.0
    llm_max_retries: int = 2
    llm_max_output_tokens: int = 4000
    llm_estimated_cost_per_1k_input: float = 0.0
    llm_estimated_cost_per_1k_output: float = 0.0

    # Image generation (visual pipeline).
    #
    # The active provider is normally a row in ``image_provider_configs`` where
    # the API key is referenced by *environment variable name*. When no row is
    # active, the pipeline falls back to these environment values so images
    # can be generated without touching the database. The key is resolved only
    # at call time and is never stored in the database or echoed in responses.
    image_provider_type: str = "openai_images"
    image_provider_base_url: str = "https://api.openai.com/v1"
    image_api_key: SecretStr | None = None
    image_model_name: str = "gpt-image-1"

    # Topic scoring weights (normalized by the scoring service)
    scoring_weight_trend: float = 0.20
    scoring_weight_relevance: float = 0.30
    scoring_weight_educational: float = 0.20
    scoring_weight_audience: float = 0.15
    scoring_weight_course: float = 0.15

    # Durable workflow execution.
    #
    # ``background`` keeps the zero-infrastructure default for development and
    # single-process deployments: the HTTP request schedules the run via
    # FastAPI BackgroundTasks. ``worker`` only enqueues the run and leaves it
    # for ``app.worker.WorkflowWorker``, which claims pending runs with
    # ``FOR UPDATE SKIP LOCKED``. Production should use ``worker`` so an API
    # restart cannot drop an accepted job.
    workflow_execution_mode: Literal["background", "worker"] = "background"
    # Start the worker inside the API process (single-container deployment).
    # Off by default: run ``python -m app.worker`` as a separate process.
    workflow_worker_embedded: bool = False
    workflow_worker_poll_seconds: float = 2.0
    workflow_worker_heartbeat_seconds: int = 30
    # A run whose heartbeat is older than this lease is considered abandoned.
    workflow_worker_lease_seconds: int = 300
    workflow_worker_max_attempts: int = 3

    # Authentication & RBAC.
    #
    # Disabled by default so development and the test suite keep working
    # without user setup. Production MUST set AUTH_ENABLED=true together with
    # AUTH_SECRET_KEY; the validator below refuses to start production with
    # auth disabled. There is no default admin password: bootstrap the first
    # admin with AUTH_BOOTSTRAP_ADMIN_EMAIL/AUTH_BOOTSTRAP_ADMIN_PASSWORD env
    # vars or the ``python -m app.auth_cli bootstrap`` command.
    auth_enabled: bool = False
    auth_secret_key: SecretStr | None = None
    auth_token_ttl_seconds: int = 86_400
    auth_pbkdf2_iterations: int = 200_000
    auth_bootstrap_admin_username: str | None = None
    auth_bootstrap_admin_email: str | None = None
    auth_bootstrap_admin_password: SecretStr | None = None
    auth_min_password_length: int = 10
    # Documented bootstrap super-admin seeded idempotently by ``python -m app.seed``.
    # The password policy is intentionally bypassed for this one account.
    auth_default_admin_username: str = "admin"
    auth_default_admin_password: SecretStr = SecretStr("admin")

    # Content generation
    writer_max_attempts: int = 2
    # Bounded automatic revision loop per content item (0 disables revisions).
    content_max_revisions: int = 2
    telegram_ai_signature: str = "کانال هوش‌مصنوعی کافه‌تدریس: @Cafetadrispro"
    telegram_academic_signature: str = "@konkoorMBA | دپارتمان MBA"
    telegram_academic_series: str = "چراغ مطالعه"
    telegram_academic_closing: str = "بیایید با هم یاد بگیریم چطور بهتر یاد بگیریم."

    # Telegram publishing (Phase 6). The bot token is secret and must only come
    # from the environment; it is never logged or returned by the API.
    telegram_bot_token: SecretStr | None = None
    # The mandate spells the variable ``TELEGRAM_CHANNE_USERNAME``; the standard
    # spelling is accepted as an alias so both work.
    telegram_channel_username: str | None = Field(
        default=None,
        validation_alias=AliasChoices("TELEGRAM_CHANNEL_USERNAME", "TELEGRAM_CHANNE_USERNAME"),
    )
    telegram_api_base_url: str = "https://api.telegram.org"
    telegram_timeout_seconds: float = 20.0
    telegram_max_attempts: int = 3
    telegram_retry_base_seconds: int = 5
    telegram_max_text_length: int = 4096
    telegram_max_caption_length: int = 1024

    # OpenTelemetry (Phase 7). Disabled by default; enabled explicitly or by
    # setting an OTLP endpoint. Standard OTEL_* env names are honoured.
    otel_enabled: bool = False
    otel_service_name: str = "cafetadris-backend"
    otel_exporter_otlp_endpoint: str | None = None
    otel_exporter_otlp_headers: str | None = None
    otel_metrics_interval_ms: int = 60_000
    otel_trace_sample_ratio: float = 1.0

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        return value.upper()

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _normalize_llm_provider(cls, value: object) -> object:
        """Accept common OpenAI-compatible vendor names as aliases.

        Any vendor that exposes the OpenAI chat-completions API (AvalAI,
        GapGPT, OpenRouter, ...) uses the same provider implementation; only
        the base URL, key and model differ.
        """
        if not isinstance(value, str):
            return value
        normalized = value.strip().lower().replace("-", "_")
        aliases = {
            "mock": "mock",
            "openai": "openai_compatible",
            "openai_compatible": "openai_compatible",
            "avalai": "openai_compatible",
            "gapgpt": "openai_compatible",
            "openrouter": "openai_compatible",
        }
        return aliases.get(normalized, value)

    @model_validator(mode="after")
    def _validate_provider_credentials(self) -> Settings:
        if self.llm_provider == "openai_compatible" and not self.llm_api_key and self.environment == "production":
            # Fail fast in production; development can still boot to surface the error clearly.
            raise ValueError("LLM_API_KEY is required when LLM_PROVIDER=openai_compatible")
        if self.environment == "production":
            # There are no insecure default credentials: auth must be explicit.
            if not self.auth_enabled:
                raise ValueError("AUTH_ENABLED=true is required in production")
            if not self.auth_secret_key:
                raise ValueError("AUTH_SECRET_KEY is required in production when auth is enabled")
        if self.auth_enabled and not self.auth_secret_key and self.environment != "test":
            raise ValueError("AUTH_SECRET_KEY is required when AUTH_ENABLED=true")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def allowed_content_types(self) -> set[str]:
        return {
            content_type.strip().lower()
            for content_type in self.fetch_allowed_content_types.split(",")
            if content_type.strip()
        }

    @property
    def allowed_fetch_ports(self) -> set[int]:
        ports: set[int] = set()
        for value in self.fetch_allowed_ports.split(","):
            value = value.strip()
            if value.isdigit():
                ports.add(int(value))
        return ports or {80, 443}

    @property
    def allowed_upload_image_types(self) -> set[str]:
        return {
            content_type.strip().lower()
            for content_type in self.image_allowed_upload_types.split(",")
            if content_type.strip()
        }

    @property
    def scoring_weights(self) -> dict[str, float]:
        return {
            "trend": self.scoring_weight_trend,
            "relevance": self.scoring_weight_relevance,
            "educational_value": self.scoring_weight_educational,
            "audience_interest": self.scoring_weight_audience,
            "course_relevance": self.scoring_weight_course,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
