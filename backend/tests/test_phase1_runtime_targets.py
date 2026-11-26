"""Phase 1: writer-config targets are goals, not hard gates.

Lowering the runtime limits (پیکربندی) for faster test runs must keep the whole
pipeline usable end to end: approval batches, selections, deep research and the
content packages view all follow the actual editorial batch instead of
demanding the default counts. Also covers the environment fallback for the
image provider so images can be generated without a database row.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.core.errors import BusinessRuleError
from app.models.discovery import DiscoveryCycle
from app.models.editorial import ContentSelection
from app.models.enums import (
    ApprovalDecision,
    ContentChannel,
    ContentPackageStatus,
    DiscoveryCycleStatus,
    SelectionType,
    WorkflowStatus,
)
from app.models.intelligence import ImageProviderConfig
from app.models.workflow import WorkflowRun
from app.providers.llm.mock import MockLLMProvider
from app.schemas.approvals import ApprovalDecisionInput, ApprovalSubmitRequest
from app.services.approvals import ApprovalService
from app.services.content import ContentGenerationService
from app.services.runtime_settings import RuntimeSettingsService
from app.services.selections import SelectionService
from app.services.visual import VisualService
from app.services.workflows import WorkflowService
from tests.factories import _brief, _category, _topic

LOWERED_LIMITS = {
    "discovery_target_ai": 2,
    "discovery_target_academic": 2,
    "approval_target_ai": 2,
    "approval_target_academic": 2,
    "reels_target_ai": 1,
    "reels_target_academic": 1,
    "long_form_target_ai": 1,
    "long_form_target_academic": 1,
}


def _small_batch(db, *, reels: int = 1, long_form: int = 1) -> SimpleNamespace:  # type: ignore[no-untyped-def]
    """A reduced editorial batch: 3 AI + 2 academic approved topics with briefs."""
    ai = _category(db, "ai")
    academic = _category(db, "academic")
    now = datetime.now(UTC)
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.COMPLETED.value,
        target_ai_count=2,
        target_academic_count=2,
        started_at=now,
        completed_at=now,
        extra_metadata={"fixture": True},
    )
    db.add(cycle)
    db.flush()

    ai_topics = [_topic(db, cycle, ai, f"موضوع تستی هوش مصنوعی {index}", 90.0 - index) for index in range(1, 4)]
    academic_topics = [
        _topic(db, cycle, academic, f"روش تستی مطالعه {index}", 89.0 - index) for index in range(1, 3)
    ]
    for topic in [*ai_topics, *academic_topics]:
        _brief(db, topic)

    selections: list[ContentSelection] = []
    if reels:
        selections.append(
            ContentSelection(
                topic_id=ai_topics[0].id,
                discovery_cycle_id=cycle.id,
                selection_type=SelectionType.REELS.value,
                category_id=ai.id,
                is_submitted=True,
                selected_at=now,
            )
        )
    if long_form:
        selections.append(
            ContentSelection(
                topic_id=ai_topics[1].id,
                discovery_cycle_id=cycle.id,
                selection_type=SelectionType.LONG_FORM.value,
                category_id=ai.id,
                is_submitted=True,
                selected_at=now,
            )
        )
    db.add_all(selections)
    db.commit()
    return SimpleNamespace(cycle=cycle, ai_topics=ai_topics, academic_topics=academic_topics)


def test_enqueue_research_allows_smaller_approved_batch(db, seeded) -> None:  # type: ignore[no-untyped-def]
    batch = _small_batch(db)
    RuntimeSettingsService(db).update_limits(LOWERED_LIMITS)

    # Previously this raised "Research requires exactly N approved ... topics".
    workflow = WorkflowService(db).enqueue_research(batch.cycle.id)
    assert workflow.status == WorkflowStatus.PENDING.value
    assert workflow.extra_metadata["topics"] == 5


def test_approvals_validate_allows_partial_batch(db, seeded) -> None:  # type: ignore[no-untyped-def]
    batch = _small_batch(db)
    RuntimeSettingsService(db).update_limits(LOWERED_LIMITS)

    service = ApprovalService(db)
    validation = service.validate(
        batch.cycle.id,
        ApprovalSubmitRequest(
            reviewer_id="reviewer-1",
            decisions=[ApprovalDecisionInput(topic_id=batch.ai_topics[0].id, decision=ApprovalDecision.APPROVED)],
        ),
    )
    # Fewer approved topics than the target is a warning, not a blocker.
    assert validation.valid is True
    assert not validation.errors
    assert any("target" in warning for warning in validation.warnings)


def test_selections_validate_allows_partial_batch(db, seeded) -> None:  # type: ignore[no-untyped-def]
    batch = _small_batch(db)
    RuntimeSettingsService(db).update_limits(LOWERED_LIMITS)

    service = SelectionService(db)
    validation = service.validate(batch.cycle.id, SelectionType.REELS.value, [batch.ai_topics[1].id])
    assert validation.valid is True
    assert not validation.errors
    assert validation.selected["ai"] == 1

    submitted = service.submit(batch.cycle.id, SelectionType.REELS.value, [batch.ai_topics[1].id])
    assert submitted.submitted is True


def test_content_packages_follow_actual_batch_not_targets(db, seeded) -> None:  # type: ignore[no-untyped-def]
    """Lowered پیکربندی numbers must not block or distort the packages flow."""
    batch = _small_batch(db, reels=1, long_form=1)
    RuntimeSettingsService(db).update_limits(LOWERED_LIMITS)

    workflow = WorkflowRun(
        workflow_type="content_generation",
        discovery_cycle_id=batch.cycle.id,
        status=WorkflowStatus.RUNNING.value,
        progress=0,
        extra_metadata={},
    )
    db.add(workflow)
    db.commit()

    service = ContentGenerationService(db, llm_provider=MockLLMProvider())
    result = service.ensure_cycle_content(batch.cycle.id, workflow)

    # 5 approved topics (telegram) + 1 reels + 1 blog + 1 youtube = 8 items,
    # not the default 72 the configured targets used to demand.
    assert result.status == WorkflowStatus.COMPLETED.value
    assert result.counts["total"] == 8
    assert result.counts["generated"] == 8
    assert result.counts["telegram"] == 5
    assert result.counts["reels"] == 1
    assert result.counts["blog"] == 1
    assert result.counts["youtube"] == 1

    progress = service.progress(batch.cycle.id)
    assert progress["expected_total"] == 8
    assert progress["expected_by_channel"][ContentChannel.TELEGRAM.value] == 5
    assert progress["expected_by_channel"][ContentChannel.INSTAGRAM_REELS.value] == 1
    assert progress["by_channel"][ContentChannel.TELEGRAM.value]["total"] == 5
    assert progress["is_complete"] is True

    packages = service.content.list_packages(batch.cycle.id)
    assert len(packages) == 5  # 3 AI + 2 academic approved topics


def test_content_plan_skips_channels_without_submitted_selections(db, seeded) -> None:  # type: ignore[no-untyped-def]
    batch = _small_batch(db, reels=0, long_form=0)

    workflow = WorkflowRun(
        workflow_type="content_generation",
        discovery_cycle_id=batch.cycle.id,
        status=WorkflowStatus.RUNNING.value,
        progress=0,
        extra_metadata={},
    )
    db.add(workflow)
    db.commit()

    service = ContentGenerationService(db, llm_provider=MockLLMProvider())
    result = service.ensure_cycle_content(batch.cycle.id, workflow)

    assert result.status == WorkflowStatus.COMPLETED.value
    assert result.counts["total"] == 5  # telegram only
    assert result.counts["reels"] == 0
    assert result.counts["blog"] == 0
    assert result.counts["youtube"] == 0

    packages = service.content.list_packages(batch.cycle.id)
    assert all(
        package.status == ContentPackageStatus.COMPLETED.value for package in packages
    ), "telegram packages are complete even without reels/long-form selections"


def test_partial_selection_submission_still_blocks_generation(db, seeded) -> None:  # type: ignore[no-untyped-def]
    """A half-submitted selection remains a structural error."""
    batch = _small_batch(db)

    # Force one submitted reels row plus one draft row on another topic.
    db.add(
        ContentSelection(
            topic_id=batch.academic_topics[0].id,
            discovery_cycle_id=batch.cycle.id,
            selection_type=SelectionType.REELS.value,
            category_id=batch.academic_topics[0].category_id,
            is_submitted=False,
        )
    )
    db.commit()

    service = ContentGenerationService(db, llm_provider=MockLLMProvider())
    workflow = WorkflowRun(
        workflow_type="content_generation",
        discovery_cycle_id=batch.cycle.id,
        status=WorkflowStatus.RUNNING.value,
        progress=0,
        extra_metadata={},
    )
    db.add(workflow)
    db.commit()

    with pytest.raises(BusinessRuleError):
        service.build_plan(batch.cycle.id)


def test_image_provider_env_fallback_without_db_row(db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """No DB config + IMAGE_API_KEY set → the pipeline falls back to the env."""
    monkeypatch.setenv("IMAGE_API_KEY", "test-image-key")
    settings = get_settings()

    config = VisualService(db)._active_provider_config()

    assert config.name == "env"
    assert config.provider_type == "openai_images"
    assert config.api_key_env_var == "IMAGE_API_KEY"
    assert config.base_url == settings.image_provider_base_url
    assert config.model_name == settings.image_model_name


def test_image_provider_env_fallback_requires_the_key(db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """No DB config and no IMAGE_API_KEY → a clear, actionable error."""
    monkeypatch.delenv("IMAGE_API_KEY", raising=False)

    with pytest.raises(BusinessRuleError) as excinfo:
        VisualService(db)._active_provider_config()
    assert "IMAGE_API_KEY" in str(excinfo.value)


def test_db_provider_config_takes_precedence_over_env(db) -> None:  # type: ignore[no-untyped-def]
    db.add(
        ImageProviderConfig(
            name="custom",
            provider_type="openai_images",
            base_url="https://images.example.com/v1",
            model_name="custom-image-model",
            api_key_env_var="CUSTOM_IMAGE_KEY",
            is_active=True,
        )
    )
    db.commit()
    config = VisualService(db)._active_provider_config()
    assert config.name == "custom"
    assert config.base_url == "https://images.example.com/v1"
    assert config.model_name == "custom-image-model"
    assert config.api_key_env_var == "CUSTOM_IMAGE_KEY"


def test_image_provider_key_resolved_from_settings_env_file_value(db) -> None:  # type: ignore[no-untyped-def]
    """A key that only exists in Settings (read from .env) must drive generation.

    The deployment sets IMAGE_API_KEY in the .env file; pydantic-settings reads
    it into Settings while the process environment stays empty. The factory
    must resolve the key through Settings for the environment fallback config.
    """
    from app.core.config import Settings
    from app.providers.images.factory import build_image_provider
    from app.providers.images.openai_compatible import OpenAICompatibleImageProvider

    settings = Settings(image_api_key="env-file-key")
    config = VisualService(db, settings=settings)._active_provider_config()
    provider = build_image_provider(config, settings)
    assert isinstance(provider, OpenAICompatibleImageProvider)


def test_openrouter_image_provider_defaults_and_attribution(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """OpenRouter image configs fall back to the documented defaults and headers."""
    from app.core.config import Settings
    from app.models.intelligence import ImageProviderConfig
    from app.providers.images.base import ImageGenerationRequest
    from app.providers.images.factory import build_image_provider
    from app.providers.images.openrouter import OpenRouterImageProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    settings = Settings(environment="test")
    config = ImageProviderConfig(
        name="openrouter",
        provider_type="openrouter_images",
        base_url="",
        model_name="",
        api_key_env_var="OPENROUTER_API_KEY",
        extra_settings={"referrer": "https://cafetadris.example", "title": "CaféTadris"},
        is_active=True,
    )

    provider = build_image_provider(config, settings)
    assert isinstance(provider, OpenRouterImageProvider)
    assert provider.base_url == "https://openrouter.ai/api/v1"
    assert provider.model == "google/gemini-2.5-flash-image"

    captured: dict[str, object] = {}

    class FakeResponse:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"data": [{"b64_json": "aGVsbG8="}]}

    def fake_post(*args, **kwargs):  # type: ignore[no-untyped-def]
        captured["url"] = args[1]
        captured["json"] = kwargs["json"]
        captured["headers"] = kwargs["headers"]
        return FakeResponse()

    monkeypatch.setattr("httpx.Client.post", fake_post)
    result = provider.generate(
        ImageGenerationRequest(prompt="یک تصویر آموزشی", aspect_ratio="16:9")
    )

    assert result.image_bytes == b"hello"
    assert result.requested_size == "1792x1024"
    assert captured["url"] == "https://openrouter.ai/api/v1/images"
    assert captured["headers"]["Authorization"] == "Bearer test-openrouter-key"
    assert captured["headers"]["HTTP-Referer"] == "https://cafetadris.example"
    assert captured["headers"]["X-Title"] == "CaféTadris"
    assert captured["json"]["model"] == "google/gemini-2.5-flash-image"
    assert captured["json"]["aspect_ratio"] == "16:9"


def test_unsupported_image_provider_type_is_rejected() -> None:
    from app.core.config import Settings
    from app.models.intelligence import ImageProviderConfig
    from app.providers.images.factory import build_image_provider

    config = ImageProviderConfig(
        name="unknown",
        provider_type="not-a-provider",
        base_url="https://example.com",
        model_name="x",
        api_key_env_var="X",
        is_active=True,
    )
    with pytest.raises(BusinessRuleError):
        build_image_provider(config, Settings(environment="test"))


def test_env_fallback_can_select_openrouter_images(db) -> None:  # type: ignore[no-untyped-def]
    """IMAGE_PROVIDER_TYPE lets the no-DB fallback use the OpenRouter adapter."""
    from app.core.config import Settings

    settings = Settings(
        environment="test",
        image_provider_type="openrouter_images",
        image_provider_base_url="https://openrouter.ai/api/v1",
        image_api_key="env-file-key",
        image_model_name="recraft/recraft-v4.1-flash-v2:free",
    )
    config = VisualService(db, settings=settings)._active_provider_config()

    assert config.provider_type == "openrouter_images"
    assert config.base_url == "https://openrouter.ai/api/v1"
    assert config.model_name == "recraft/recraft-v4.1-flash-v2:free"


# ---------------------------------------------------- Phase 9: settings completeness


def test_all_runtime_keys_round_trip_through_the_api(client, db, seeded) -> None:
    """Every DEFAULT_LIMITS key is accepted by PUT, persisted and returned.

    Phase 9 guard against contract drift: the payload schema is generated
    from LIMIT_BOUNDS, so this enumeration must stay in sync.
    """
    from app.services.runtime_settings import DEFAULT_LIMITS, LIMIT_BOUNDS

    service = RuntimeSettingsService(db)
    payload = {}
    for key, (_low, high) in LIMIT_BOUNDS.items():
        current = service.get_limits()[key]
        payload[key] = high - 1 if current >= high else current + 1

    response = client.put("/api/v1/writer-config/limits", json=payload)
    assert response.status_code == 200, response.text
    values = response.json()["values"]
    for key, target in payload.items():
        assert values[key] == target, f"{key} did not round-trip"

    # Persisted: a fresh read sees the same values.
    again = client.get("/api/v1/writer-config/limits")
    assert again.status_code == 200
    assert again.json()["values"] == values

    # Bounds ride along for every key.
    assert set(again.json()["bounds"]) == set(DEFAULT_LIMITS)


def test_unknown_and_out_of_bounds_keys_are_rejected(client, seeded) -> None:
    """Unknown keys get a 422 — never a silent no-op (Phase 9)."""
    unknown = client.put("/api/v1/writer-config/limits", json={"definitely_not_a_key": 5})
    assert unknown.status_code == 422

    above = client.put("/api/v1/writer-config/limits", json={"content_processes": 99})
    assert above.status_code == 422

    below = client.put("/api/v1/writer-config/limits", json={"content_processes": 0})
    assert below.status_code == 422


def test_service_rejects_unknown_keys_and_preserves_current_values(db, seeded) -> None:
    """Direct service callers get a ValueError for unknown keys."""
    service = RuntimeSettingsService(db)
    before = service.get_limits()

    with pytest.raises(ValueError, match="Unknown runtime limit"):
        service.update_limits({"not_a_real_limit": 3})

    assert service.get_limits() == before  # nothing changed, nothing reset


def test_phase9_search_and_cache_keys_editable_and_consumed(client, db, seeded) -> None:
    """The search budget and cache TTL are runtime-editable and read back."""
    response = client.put(
        "/api/v1/writer-config/limits",
        json={"search_max_credits_per_run": 7, "source_cache_ttl_days": 45},
    )
    assert response.status_code == 200, response.text
    values = response.json()["values"]
    assert values["search_max_credits_per_run"] == 7
    assert values["source_cache_ttl_days"] == 45

    service = RuntimeSettingsService(db)
    assert service.get("search_max_credits_per_run") == 7
    assert service.get("source_cache_ttl_days") == 45

    # The writer-config page reads the runtime value for the search config.
    page = client.get("/api/v1/writer-config")
    assert page.status_code == 200
    assert page.json()["search"]["max_credits_per_run"] == 7
