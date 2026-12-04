"""Human-controlled visual production workflow.

Pipeline per content item:

1. **Brief** — a deterministic Visual Brief + draft image prompt is composed
   from the item, its research brief and the active channel guideline. No LLM
   is involved, so the prompt is reviewable and reproducible.
2. **Copy Prompt** — the draft prompt is returned to the caller; nothing calls
   a provider at this step.
3. **Approve & Generate** — the user approves a prompt; generation uses the
   approved text byte for byte, never a re-derived variant.
4. **Manual upload** — a first-class alternative to generation with the same
   storage, validation and provenance rules.
5. **Asset library** — every generated/uploaded image keeps prompt, provider,
   model and checksum for audit.

Secrets: provider configs store the *name* of the environment variable that
holds the API key. The key is resolved only at call time and never returned by
any API response or log line.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError, NotFoundError, ProviderError
from app.models.content import ContentItem
from app.models.enums import ImageAssetSource, VisualBriefStatus
from app.models.intelligence import (
    ImageAsset,
    ImageGuideline,
    ImageProviderConfig,
    VisualBrief,
)
from app.providers.images.base import ImageGenerationRequest
from app.providers.images.factory import (
    DEFAULT_OPENROUTER_BASE_URL,
    DEFAULT_OPENROUTER_MODEL,
    build_image_provider,
    resolve_api_key,
)
from app.providers.storage.local import LocalFileStorage
from app.repositories.intelligence import AuditRepository

logger = logging.getLogger(__name__)

# Per-channel defaults; guidelines may override the prompt fragment but not the
# aspect ratio of a channel's primary placement.
CHANNEL_ASPECT_RATIO = {
    "telegram": "1:1",
    "instagram_reels": "9:16",
    "blog": "16:9",
    "youtube": "16:9",
}

# Allowed byte prefixes, checked in addition to the declared content type so a
# renamed executable cannot pass as an image.
MAGIC_BYTES = {
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
    "image/webp": b"RIFF",
}

ACTIVE_STATUSES = {
    VisualBriefStatus.DRAFT.value,
    VisualBriefStatus.PROMPT_READY.value,
    VisualBriefStatus.PROMPT_APPROVED.value,
    VisualBriefStatus.REJECTED.value,
}

PROVIDER_TYPES = {"openai_images", "openrouter_images", "mock"}

# Extra settings are provider options, never secrets. Drop anything that looks
# like a credential so a key cannot be smuggled into the database through the
# settings form.
_SECRET_SETTING_MARKERS = ("key", "token", "secret", "password", "authorization")


def _sanitize_extra_settings(settings: dict[str, Any] | None) -> dict[str, Any]:
    if not settings:
        return {}
    cleaned: dict[str, Any] = {}
    for raw_key, value in settings.items():
        key = str(raw_key).strip()
        if not key or any(marker in key.lower() for marker in _SECRET_SETTING_MARKERS):
            continue
        if value is None or isinstance(value, (str, int, float, bool, list, dict)):
            cleaned[key] = value
    return cleaned


class VisualService:
    def __init__(self, db: Session, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.audit = AuditRepository(db)
        self.storage = LocalFileStorage(self.settings.storage_root)

    # ------------------------------------------------------------- briefs

    def create_brief(
        self,
        content_item_id: uuid.UUID,
        *,
        actor: str = "system",
        placement: str = "cover",
    ) -> VisualBrief:
        item = self.db.get(ContentItem, content_item_id)
        if item is None:
            raise NotFoundError("Content item not found")

        channel = item.channel
        aspect_ratio = CHANNEL_ASPECT_RATIO.get(channel or "", "1:1")
        guideline = self._active_guideline(channel)
        prompt = self._compose_prompt(item, guideline)
        # Each brief for an item is a new version; (item, version) is unique.
        next_version = (
            int(
                self.db.query(func.max(VisualBrief.prompt_version))
                .filter(VisualBrief.content_item_id == item.id)
                .scalar()
                or 0
            )
            + 1
        )

        brief = VisualBrief(
            content_item_id=item.id,
            topic_id=item.topic_id,
            channel=channel,
            placement=placement,
            aspect_ratio=aspect_ratio,
            style_notes=self._style_notes(item, guideline),
            prompt_text=prompt,
            prompt_version=next_version,
            status=VisualBriefStatus.PROMPT_READY.value,
            guideline_id=guideline.id if guideline else None,
        )
        self.db.add(brief)
        self.db.flush()
        self.audit.add(
            event_type="visual_brief_created",
            entity_type="visual_brief",
            entity_id=brief.id,
            actor=actor,
            details={"content_item_id": str(item.id), "channel": channel},
        )
        self.db.commit()
        return brief

    def get_brief(self, brief_id: uuid.UUID) -> VisualBrief:
        brief = self.db.get(VisualBrief, brief_id)
        if brief is None:
            raise NotFoundError("Visual brief not found")
        return brief

    def list_briefs_for_item(self, content_item_id: uuid.UUID) -> list[VisualBrief]:
        return list(
            self.db.query(VisualBrief)
            .filter(VisualBrief.content_item_id == content_item_id)
            .order_by(VisualBrief.prompt_version.desc())
            .all()
        )

    def update_prompt(
        self,
        brief_id: uuid.UUID,
        prompt_text: str,
        *,
        actor: str = "system",
    ) -> VisualBrief:
        brief = self.get_brief(brief_id)
        if prompt_text is None or not prompt_text.strip():
            raise BusinessRuleError("Prompt text must not be empty.")
        if len(prompt_text) > 4000:
            raise BusinessRuleError("Prompt text must be at most 4000 characters.")
        if brief.status not in ACTIVE_STATUSES:
            raise BusinessRuleError(
                "Only a prompt that has not been generated can be edited.",
                details={"status": brief.status},
            )
        if brief.status == VisualBriefStatus.PROMPT_APPROVED.value:
            # Editing an approved prompt revokes the approval explicitly.
            brief.status = VisualBriefStatus.DRAFT.value
            brief.approved_prompt = None
            brief.approved_by = None
            brief.approved_at = None
        brief.prompt_text = prompt_text.strip()
        self.audit.add(
            event_type="visual_prompt_updated",
            entity_type="visual_brief",
            entity_id=brief.id,
            actor=actor,
            details={"prompt_version": brief.prompt_version},
        )
        self.db.commit()
        return brief

    def approve_prompt(
        self,
        brief_id: uuid.UUID,
        *,
        approved_prompt: str,
        approver: str,
    ) -> VisualBrief:
        """Approve a prompt for generation.

        ``approved_prompt`` is stored verbatim; ``generate`` later sends exactly
        this string to the provider. Nothing is generated here.
        """

        brief = self.get_brief(brief_id)
        if approved_prompt is None or not approved_prompt.strip():
            raise BusinessRuleError("The approved prompt must not be empty.")
        if brief.status not in ACTIVE_STATUSES:
            raise BusinessRuleError(
                "This prompt has already been used for generation; create a new version.",
                details={"status": brief.status},
            )
        brief.approved_prompt = approved_prompt.strip()
        brief.approved_by = approver
        brief.approved_at = self._now()
        brief.status = VisualBriefStatus.PROMPT_APPROVED.value
        self.audit.add(
            event_type="visual_prompt_approved",
            entity_type="visual_brief",
            entity_id=brief.id,
            actor=approver,
            details={"prompt_version": brief.prompt_version, "prompt": brief.approved_prompt[:200]},
        )
        self.db.commit()
        return brief

    # ----------------------------------------------------------- generation

    def _notify_image_outcome(
        self,
        brief: VisualBrief,
        *,
        ok: bool,
        title: str,
        body: str,
    ) -> None:
        """Best-effort in-app notification linked to the real content item."""

        from app.services.notifications import NotificationService, emit_safely

        item = self.db.get(ContentItem, brief.content_item_id)
        if item is None:
            return
        category_id = item.topic.category_id if item.topic else None
        emit_safely(
            lambda: NotificationService(self.db).notify_roles(
                ["editor", "reviewer"],
                kind="image.generated" if ok else "image.failed",
                title=title,
                body=body,
                link=f"/cycles/{item.discovery_cycle_id}/content/{item.id}",
                category_id=category_id,
                cycle_id=item.discovery_cycle_id,
                dedupe_key=(
                    f"image-{'ok' if ok else 'failed'}:{brief.id}:"
                    f"{brief.generation_completed_at.isoformat() if brief.generation_completed_at else ''}"
                ),
            )
        )

    def generate(self, brief_id: uuid.UUID, *, actor: str = "system") -> ImageAsset:
        brief = self.get_brief(brief_id)
        if brief.status != VisualBriefStatus.PROMPT_APPROVED.value or not brief.approved_prompt:
            raise BusinessRuleError(
                "Images can only be generated from an approved prompt.",
                details={"status": brief.status},
            )

        config = self._active_provider_config()
        provider = build_image_provider(config, self.settings)
        brief.generation_status = "generating"
        brief.generation_error = None
        brief.generation_started_at = datetime.now(UTC)
        brief.generation_completed_at = None
        self.db.commit()
        try:
            result = provider.generate(
                ImageGenerationRequest(prompt=brief.approved_prompt, aspect_ratio=brief.aspect_ratio)
            )
        except Exception as exc:
            brief.generation_status = "failed"
            brief.generation_error = str(exc)[:2000]
            brief.generation_completed_at = datetime.now(UTC)
            self.db.commit()
            self._notify_image_outcome(
                brief,
                ok=False,
                title="تولید تصویر ناموفق بود",
                body=f"تولید تصویر برای «{brief.channel}» انجام نشد: {str(exc)[:200]}",
            )
            raise

        asset = self._store_asset(
            brief,
            data=result.image_bytes,
            content_type=result.content_type,
            source=ImageAssetSource.GENERATED.value,
            provider=result.provider,
            model=result.model,
            prompt_used=brief.approved_prompt,
            original_filename=None,
            actor=actor,
        )
        brief.status = VisualBriefStatus.GENERATED.value
        brief.generation_status = "completed"
        brief.generation_completed_at = datetime.now(UTC)
        self.audit.add(
            event_type="image_generated",
            entity_type="image_asset",
            entity_id=asset.id,
            actor=actor,
            details={
                "visual_brief_id": str(brief.id),
                "provider": result.provider,
                "model": result.model,
                "prompt_sha256": hashlib.sha256((brief.approved_prompt).encode()).hexdigest(),
            },
        )
        self.db.commit()
        self._notify_image_outcome(
            brief,
            ok=True,
            title="تصویر تولید شد",
            body=f"تصویر نهایی برای کانال «{brief.channel}» آماده بررسی و انتخاب است.",
        )
        return asset

    # --------------------------------------------------------------- upload

    def upload(
        self,
        brief_id: uuid.UUID,
        *,
        data: bytes,
        filename: str,
        content_type: str,
        actor: str = "system",
    ) -> ImageAsset:
        """Store a manually uploaded image (first-class alternative)."""

        brief = self.get_brief(brief_id)
        allowed = self.settings.allowed_upload_image_types
        normalized_type = (content_type or "").split(";")[0].strip().lower()
        if normalized_type not in allowed:
            raise BusinessRuleError(
                f"Upload type '{normalized_type or 'unknown'}' is not allowed.",
                details={"allowed": sorted(allowed)},
            )
        if len(data) == 0:
            raise BusinessRuleError("The uploaded file is empty.")
        if len(data) > self.settings.image_upload_max_bytes:
            raise BusinessRuleError(
                f"The uploaded file exceeds the {self.settings.image_upload_max_bytes} byte limit."
            )
        magic = MAGIC_BYTES.get(normalized_type)
        if magic and not data.startswith(magic):
            raise BusinessRuleError("The file content does not match its declared image type.")

        asset = self._store_asset(
            brief,
            data=data,
            content_type=normalized_type,
            source=ImageAssetSource.MANUAL_UPLOAD.value,
            provider=None,
            model=None,
            prompt_used=None,
            original_filename=(filename or "upload")[:255],
            actor=actor,
        )
        if brief.status in ACTIVE_STATUSES:
            brief.status = VisualBriefStatus.UPLOADED.value
        brief.generation_status = "completed"
        brief.generation_error = None
        brief.generation_completed_at = datetime.now(UTC)
        self.audit.add(
            event_type="image_uploaded",
            entity_type="image_asset",
            entity_id=asset.id,
            actor=actor,
            details={"visual_brief_id": str(brief.id), "size_bytes": len(data)},
        )
        self.db.commit()
        self._notify_image_outcome(
            brief,
            ok=True,
            title="تصویر بارگذاری شد",
            body=f"تصویر دستی برای کانال «{brief.channel}» ثبت و به محتوا متصل شد.",
        )
        return asset

    # --------------------------------------------------------------- assets

    def list_assets(self, content_item_id: uuid.UUID) -> list[ImageAsset]:
        return list(
            self.db.query(ImageAsset)
            .filter(ImageAsset.content_item_id == content_item_id)
            .order_by(ImageAsset.created_at.desc())
            .all()
        )

    def get_asset(self, asset_id: uuid.UUID) -> ImageAsset:
        asset = self.db.get(ImageAsset, asset_id)
        if asset is None:
            raise NotFoundError("Image asset not found")
        return asset

    def read_asset_file(self, asset_id: uuid.UUID) -> bytes:
        asset = self.get_asset(asset_id)
        return self.storage.read(asset.storage_path)

    def select_asset(self, asset_id: uuid.UUID, *, actor: str = "system") -> ImageAsset:
        asset = self.get_asset(asset_id)
        # Exactly one selected asset per content item keeps export deterministic.
        for other in self.list_assets(asset.content_item_id):
            if other.is_selected and other.id != asset.id:
                other.is_selected = False
        asset.is_selected = True
        brief = self.db.get(VisualBrief, asset.visual_brief_id)
        if brief is not None:
            brief.status = VisualBriefStatus.SELECTED.value
        self.audit.add(
            event_type="image_selected",
            entity_type="image_asset",
            entity_id=asset.id,
            actor=actor,
            details={},
        )
        self.db.commit()
        return asset

    # ------------------------------------------------------------- provider
    #                                                         administration

    def list_provider_configs(self) -> list[ImageProviderConfig]:
        return list(self.db.query(ImageProviderConfig).order_by(ImageProviderConfig.name).all())

    def create_provider_config(
        self,
        *,
        name: str,
        provider_type: str,
        base_url: str,
        model_name: str,
        api_key_env_var: str,
        extra_settings: dict[str, Any] | None = None,
        actor: str = "system",
        is_active: bool = False,
        models: list[str] | None = None,
        is_default: bool = False,
    ) -> ImageProviderConfig:
        if provider_type not in PROVIDER_TYPES:
            raise BusinessRuleError(
                "provider_type must be one of: " + ", ".join(sorted(PROVIDER_TYPES)) + "."
            )
        if provider_type != "mock" and not api_key_env_var.strip():
            raise BusinessRuleError("An API key environment variable name is required.")
        if provider_type == "openai_images":
            if not base_url.strip():
                raise BusinessRuleError("A base URL is required.")
            if not model_name.strip():
                raise BusinessRuleError("A model name is required.")
        if provider_type == "openrouter_images":
            base_url = base_url.strip() or DEFAULT_OPENROUTER_BASE_URL
            model_name = model_name.strip() or DEFAULT_OPENROUTER_MODEL
        existing = self.db.query(ImageProviderConfig).filter(ImageProviderConfig.name == name).first()
        if existing is not None:
            raise BusinessRuleError("An image provider configuration with this name already exists.")
        config = ImageProviderConfig(
            name=name.strip(),
            provider_type=provider_type,
            base_url=(base_url or "").strip() or "unused",
            model_name=(model_name or "").strip() or "unused",
            api_key_env_var=api_key_env_var.strip(),
            extra_settings=_sanitize_extra_settings(extra_settings),
            is_active=is_active,
            models=[m.strip() for m in (models or []) if m.strip()],
            is_default=False,
        )
        if is_active:
            self._deactivate_others(config)
        self.db.add(config)
        self.db.flush()
        if is_default:
            self.set_default_provider_config(config.id, actor=actor)
        self.audit.add(
            event_type="image_provider_config_created",
            entity_type="image_provider_config",
            entity_id=config.id,
            actor=actor,
            details={"name": config.name, "provider_type": config.provider_type},
        )
        self.db.commit()
        return config

    def update_provider_config(
        self,
        config_id: uuid.UUID,
        *,
        actor: str = "system",
        base_url: str | None = None,
        model_name: str | None = None,
        api_key_env_var: str | None = None,
        extra_settings: dict[str, Any] | None = None,
        is_active: bool | None = None,
        models: list[str] | None = None,
        is_default: bool | None = None,
    ) -> ImageProviderConfig:
        config = self.db.get(ImageProviderConfig, config_id)
        if config is None:
            raise NotFoundError("Image provider configuration not found")
        if base_url is not None:
            config.base_url = base_url.strip()
        if model_name is not None:
            config.model_name = model_name.strip()
        if api_key_env_var is not None:
            config.api_key_env_var = api_key_env_var.strip()
        if extra_settings is not None:
            config.extra_settings = _sanitize_extra_settings(extra_settings)
        if models is not None:
            config.models = [m.strip() for m in models if m.strip()]
        if is_active is True:
            self._deactivate_others(config)
            config.is_active = True
        elif is_active is False:
            config.is_active = False
            if config.is_default:
                config.is_default = False
        if is_default is True:
            self.set_default_provider_config(config.id, actor=actor)
        elif is_default is False and config.is_default:
            config.is_default = False
        self.audit.add(
            event_type="image_provider_config_updated",
            entity_type="image_provider_config",
            entity_id=config.id,
            actor=actor,
            details={},
        )
        self.db.commit()
        return config

    def delete_provider_config(self, config_id: uuid.UUID, *, actor: str = "system") -> None:
        config = self.db.get(ImageProviderConfig, config_id)
        if config is None:
            raise NotFoundError("Image provider configuration not found")
        name = config.name
        self.db.delete(config)
        self.audit.add(
            event_type="image_provider_config_deleted",
            entity_type="image_provider_config",
            entity_id=None,
            actor=actor,
            details={"name": name},
        )
        self.db.commit()

    def set_default_provider_config(self, config_id: uuid.UUID, *, actor: str = "system") -> ImageProviderConfig:
        """Mark exactly one row as the deployment default (always also active)."""
        config = self.db.get(ImageProviderConfig, config_id)
        if config is None:
            raise NotFoundError("Image provider configuration not found")
        config.is_default = True
        config.is_active = True
        self.db.flush()
        for other in self.list_provider_configs():
            if other.id != config.id:
                other.is_default = False
        self.audit.add(
            event_type="image_provider_config_default_set",
            entity_type="image_provider_config",
            entity_id=config.id,
            actor=actor,
            details={"name": config.name},
        )
        self.db.commit()
        return config

    def test_provider_config(self, config_id: uuid.UUID, *, actor: str = "system") -> dict[str, Any]:
        """Probe the provider connectivity; never raises for a failed probe.

        For ``mock`` this is a local check. Real providers get a cheap
        authenticated ``GET {base_url}/models`` request. ``last_tested_at`` is
        recorded either way; the outcome is returned, not persisted.
        """
        config = self.db.get(ImageProviderConfig, config_id)
        if config is None:
            raise NotFoundError("Image provider configuration not found")
        started = time.monotonic()
        ok = False
        error: str | None = None
        try:
            build_image_provider(config, self.settings)
            if config.provider_type == "mock":
                ok = True
            else:
                self._probe_models_endpoint(config)
                ok = True
        except Exception as exc:
            error = str(exc)[:500]
        latency_ms = int((time.monotonic() - started) * 1000)
        config.last_tested_at = datetime.now(UTC)
        self.audit.add(
            event_type="image_provider_config_tested",
            entity_type="image_provider_config",
            entity_id=config.id,
            actor=actor,
            details={"ok": ok, "latency_ms": latency_ms},
        )
        self.db.commit()
        return {
            "ok": ok,
            "provider_type": config.provider_type,
            "model_name": config.model_name,
            "latency_ms": latency_ms if ok else None,
            "error": error,
            "tested_at": config.last_tested_at,
        }

    def list_provider_models(self, config_id: uuid.UUID) -> dict[str, Any]:
        """Model names for the UI dropdown: live list, else the saved list."""
        config = self.db.get(ImageProviderConfig, config_id)
        if config is None:
            raise NotFoundError("Image provider configuration not found")
        if config.provider_type == "mock":
            return {"models": ["mock"], "source": "remote"}
        try:
            return {"models": self._probe_models_endpoint(config), "source": "remote"}
        except Exception:
            configured = [str(m) for m in (config.models or []) if str(m).strip()]
            return {"models": configured, "source": "configured" if configured else "none"}

    def _probe_models_endpoint(self, config: ImageProviderConfig) -> list[str]:
        """Authenticated ``GET {base_url}/models`` with a short timeout."""
        api_key = resolve_api_key(config, self.settings)
        if not api_key:
            raise BusinessRuleError(
                f"The API key is missing: set the '{config.api_key_env_var}' environment variable.",
                details={"api_key_env_var": config.api_key_env_var},
            )
        base = (config.base_url or "").rstrip("/")
        if not base or base == "unused":
            raise BusinessRuleError("A base URL is required to reach this provider.")

        # Phase 10: the admin-provided base URL goes through the same SSRF
        # validation as every other fetch path — scheme, credentials, allowed
        # ports, private/reserved addresses and DNS resolution. The probe
        # never follows redirects (httpx default), so a validated host cannot
        # be redirected into the internal network.
        from app.providers.fetch.safe_http import FetchError, SafeWebFetcher

        fetcher = SafeWebFetcher(settings=self.settings, timeout_seconds=8.0)
        try:
            fetcher.validate_url(f"{base}/models")
        except FetchError as exc:
            raise BusinessRuleError(f"The provider base URL is not allowed: {exc}") from exc

        response = httpx.get(
            f"{base}/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=8.0,
        )
        if response.status_code != 200:
            raise ProviderError(f"The provider answered {response.status_code}.")
        payload = response.json()
        items = payload.get("data", payload) if isinstance(payload, dict) else payload
        names: list[str] = []
        for item in items or []:
            if isinstance(item, dict) and item.get("id"):
                names.append(str(item["id"]))
            elif isinstance(item, str):
                names.append(item)
        return names

    def _deactivate_others(self, config: ImageProviderConfig) -> None:
        for other in self.list_provider_configs():
            if other.id != config.id and other.is_active:
                other.is_active = False

    # ------------------------------------------------------------ guidelines

    def list_guidelines(self, *, channel: str | None = None) -> list[ImageGuideline]:
        query = self.db.query(ImageGuideline)
        if channel:
            query = query.filter(ImageGuideline.channel == channel)
        return list(query.order_by(ImageGuideline.channel, ImageGuideline.name).all())

    def create_guideline(
        self,
        *,
        channel: str,
        name: str,
        rules: dict[str, Any],
        actor: str = "system",
        is_active: bool = True,
    ) -> ImageGuideline:
        if channel not in CHANNEL_ASPECT_RATIO:
            raise BusinessRuleError(
                f"Unknown channel '{channel}'.",
                details={"known": sorted(CHANNEL_ASPECT_RATIO)},
            )
        guideline = ImageGuideline(
            channel=channel,
            name=name.strip()[:255],
            rules=rules or {},
            is_active=is_active,
            created_by=actor,
        )
        self.db.add(guideline)
        self.db.flush()
        self.audit.add(
            event_type="image_guideline_created",
            entity_type="image_guideline",
            entity_id=guideline.id,
            actor=actor,
            details={"channel": channel},
        )
        self.db.commit()
        return guideline

    # -------------------------------------------------------------- helpers

    def _active_provider_config(self) -> ImageProviderConfig:
        # Phase 7: the explicitly chosen default wins, then any active row,
        # then the environment fallback — so enabling a default in the admin
        # UI changes what generates images without a code change.
        config = (
            self.db.query(ImageProviderConfig)
            .filter(ImageProviderConfig.is_default.is_(True), ImageProviderConfig.is_active.is_(True))
            .first()
        )
        if config is not None:
            return config
        config = (
            self.db.query(ImageProviderConfig)
            .filter(ImageProviderConfig.is_active.is_(True))
            .order_by(ImageProviderConfig.created_at)
            .first()
        )
        if config is not None:
            return config

        # Environment fallback: a deployment can drive the whole visual
        # pipeline with IMAGE_API_KEY (plus optionally IMAGE_PROVIDER_BASE_URL
        # and IMAGE_MODEL_NAME) without a database row. The fallback is a
        # transient, never-persisted config; the key is resolved from the
        # environment only at call time and is never stored or echoed.
        fallback = ImageProviderConfig(
            name="env",
            provider_type=self.settings.image_provider_type,
            base_url=self.settings.image_provider_base_url,
            model_name=self.settings.image_model_name,
            api_key_env_var="IMAGE_API_KEY",
            is_active=True,
        )
        settings_key = (
            self.settings.image_api_key is not None
            and bool(self.settings.image_api_key.get_secret_value().strip())
        )
        if not os.environ.get(fallback.api_key_env_var, "").strip() and not settings_key:
            raise BusinessRuleError(
                "No active image provider is configured. Set IMAGE_API_KEY (and optionally "
                "IMAGE_PROVIDER_BASE_URL and IMAGE_MODEL_NAME) in the environment or the .env "
                "deployment file, or add an active provider row under the image settings.",
                details={"api_key_env_var": fallback.api_key_env_var},
            )
        return fallback

    def _active_guideline(self, channel: str | None) -> ImageGuideline | None:
        if not channel:
            return None
        return (
            self.db.query(ImageGuideline)
            .filter(ImageGuideline.channel == channel, ImageGuideline.is_active.is_(True))
            .order_by(ImageGuideline.updated_at.desc())
            .first()
        )

    def _compose_prompt(self, item: ContentItem, guideline: ImageGuideline | None) -> str:
        """Deterministic draft prompt built only from stored, verified data.

        The prompt references the topic and the brief's own summary; it never
        invents facts. Rules from the active guideline are appended verbatim.
        """

        topic_title = item.topic.title if item.topic else (item.title or "the approved topic")
        summary = ""
        from app.repositories.research import ResearchRepository

        research_brief = ResearchRepository(self.db).latest_brief_for_topic(item.topic_id)
        if research_brief is not None:
            summary = (research_brief.summary or "").strip()

        rules: list[str] = []
        if guideline is not None:
            for key in ("style", "palette", "constraints", "avoid"):
                value = (guideline.rules or {}).get(key)
                if isinstance(value, str) and value.strip():
                    rules.append(f"{key}: {value.strip()}")
                elif isinstance(value, list):
                    rules.append(f"{key}: " + "; ".join(str(entry) for entry in value))

        lines = [
            f"Educational illustration for an article about: {topic_title}.",
        ]
        if summary:
            lines.append(f"Context: {summary[:600]}")
        lines.append("Style: clean modern flat illustration, educational, no text inside the image.")
        if rules:
            lines.extend(rules)
        return "\n".join(lines)[:4000]

    def _style_notes(self, item: ContentItem, guideline: ImageGuideline | None) -> dict[str, Any]:
        return {
            "channel": item.channel,
            "guideline_id": str(guideline.id) if guideline else None,
            "guideline_name": guideline.name if guideline else None,
        }

    def _store_asset(
        self,
        brief: VisualBrief,
        *,
        data: bytes,
        content_type: str,
        source: str,
        provider: str | None,
        model: str | None,
        prompt_used: str | None,
        original_filename: str | None,
        actor: str,
    ) -> ImageAsset:
        extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(content_type, "bin")
        key = f"visual/{brief.content_item_id}/{uuid.uuid4().hex}.{extension}"
        stored = self.storage.save(key, data, content_type=content_type)
        asset = ImageAsset(
            visual_brief_id=brief.id,
            content_item_id=brief.content_item_id,
            source=source,
            storage_path=stored.key,
            original_filename=original_filename,
            content_type=content_type,
            size_bytes=stored.size_bytes,
            checksum=stored.sha256,
            provider=provider,
            model=model,
            prompt_used=prompt_used,
            created_by=actor,
        )
        self.db.add(asset)
        self.db.flush()
        return asset

    @staticmethod
    def _now():
        from datetime import UTC, datetime

        return datetime.now(UTC)

    # RBAC note: endpoint-level authorization (see app/services/auth.py) maps
    # roles to permissions; reviewers may approve prompts and editors may
    # generate/upload, viewers are read-only, admins manage provider configs.


__all__ = ["VisualService"]
