"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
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
    discovery_provider: Literal["duckduckgo"] = "duckduckgo"
    discovery_results_per_keyword: int = 5
    discovery_target_ai: int = 30
    discovery_target_academic: int = 30
    discovery_request_delay_seconds: float = 0.8
    discovery_max_queries_per_category: int = 40

    # Search provider
    search_timeout_seconds: float = 15.0
    search_region: str = "wt-wt"
    search_safesearch: str = "moderate"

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
    research_sources_per_topic: int = 5
    research_max_source_chars: int = 15_000
    research_search_results_per_query: int = 5
    research_min_extracted_sources: int = 1
    research_require_extracted_source: bool = False
    research_prompt_max_chars: int = 24_000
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

    # Topic scoring weights (normalized by the scoring service)
    scoring_weight_trend: float = 0.20
    scoring_weight_relevance: float = 0.30
    scoring_weight_educational: float = 0.20
    scoring_weight_audience: float = 0.15
    scoring_weight_course: float = 0.15

    # Content generation
    writer_max_attempts: int = 2
    telegram_ai_signature: str = "کانال هوش‌مصنوعی کافه‌تدریس: @Cafetadrispro"
    telegram_academic_signature: str = "@konkoorMBA | دپارتمان MBA"
    telegram_academic_series: str = "چراغ مطالعه"
    telegram_academic_closing: str = "بیایید با هم یاد بگیریم چطور بهتر یاد بگیریم."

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
