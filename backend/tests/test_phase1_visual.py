"""Phase 1: human-controlled visual production workflow.

Copy Prompt (no provider call) → Approve & Generate (exact approved prompt) →
asset library; manual upload as a first-class alternative; provider secrets
never leave the environment.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.intelligence import ImageProviderConfig


@pytest.fixture()
def item(generated_content_item):
    """One generated content item from the approved-cycle fixture."""
    return generated_content_item


@pytest.fixture()
def mock_provider_config(db):
    db.add(
        ImageProviderConfig(
            name="mock-provider",
            provider_type="mock",
            base_url="unused",
            model_name="unused",
            api_key_env_var="UNUSED_KEY",
            is_active=True,
        )
    )
    db.commit()
    return db.scalar(select(ImageProviderConfig).where(ImageProviderConfig.name == "mock-provider"))


def test_brief_creation_composes_prompt_without_provider(client, item) -> None:
    response = client.post(
        f"/api/v1/content-items/{item.id}/visual-brief",
        json={"actor": "editor-1"},
    )
    assert response.status_code == 201
    brief = response.json()
    assert brief["status"] == "prompt_ready"
    assert brief["prompt_text"].strip()
    assert brief["channel"] == item.channel
    assert "approved_prompt" in brief


def test_generate_requires_approved_prompt(client, item, mock_provider_config) -> None:
    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "editor-1"}).json()
    response = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/generate",
        json={"actor": "editor-1"},
    )
    assert response.status_code == 422
    assert "approved prompt" in response.json()["error"]["message"]


def test_approve_and_generate_uses_exact_prompt(client, item, mock_provider_config) -> None:
    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "editor-1"}).json()
    edited = f"{brief['prompt_text']}\nFix: از رنگ‌های آرام استفاده کن."
    approved = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/approve-prompt",
        json={"approved_prompt": edited, "approver": "reviewer-1"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "prompt_approved"
    assert approved.json()["approved_prompt"] == edited

    generated = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/generate",
        json={"actor": "reviewer-1"},
    )
    assert generated.status_code == 201
    asset = generated.json()
    # The provider received the exact approved prompt, byte for byte.
    assert asset["prompt_used"] == edited
    assert asset["source"] == "generated"
    assert asset["checksum"]
    brief_after = client.get(f"/api/v1/visual-briefs/{brief['id']}").json()
    assert brief_after["status"] == "generated"


def test_generate_without_provider_config_fails_cleanly(client, item) -> None:
    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "editor-1"}).json()
    client.post(
        f"/api/v1/visual-briefs/{brief['id']}/approve-prompt",
        json={"approved_prompt": brief["prompt_text"], "approver": "reviewer-1"},
    )
    response = client.post(f"/api/v1/visual-briefs/{brief['id']}/generate", json={"actor": "reviewer-1"})
    assert response.status_code == 422
    assert "image provider" in response.json()["error"]["message"].lower()


def test_missing_api_key_env_var_is_reported_without_leaking(client, item, db) -> None:
    db.add(
        ImageProviderConfig(
            name="needs-key",
            provider_type="openai_images",
            base_url="https://api.example.com/v1",
            model_name="image-model",
            api_key_env_var="DEFINITELY_UNSET_KEY_VAR",
            is_active=True,
        )
    )
    db.commit()
    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "editor-1"}).json()
    client.post(
        f"/api/v1/visual-briefs/{brief['id']}/approve-prompt",
        json={"approved_prompt": brief["prompt_text"], "approver": "reviewer-1"},
    )
    response = client.post(f"/api/v1/visual-briefs/{brief['id']}/generate", json={"actor": "reviewer-1"})
    assert response.status_code == 422
    message = response.json()["error"]["message"]
    assert "DEFINITELY_UNSET_KEY_VAR" in message
    assert "sk-" not in message


def test_provider_config_api_never_returns_a_key(client, item, mock_provider_config) -> None:
    payload = client.get("/api/v1/settings/image-providers").json()
    assert payload
    for config in payload:
        assert set(config) == {
            "id",
            "name",
            "provider_type",
            "base_url",
            "model_name",
            "api_key_env_var",
            "extra_settings",
            "is_active",
            # Phase 7 admin fields: default flag, selectable models, test
            # timestamp and a boolean saying the env var holds a value.
            "is_default",
            "models",
            "key_configured",
            "last_tested_at",
            "created_at",
        }
        assert "api_key" not in config
        assert config["api_key_env_var"]


def test_manual_upload_is_first_class(client, item, db, tmp_path, monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "editor-1"}).json()

    # A valid PNG (no approved prompt required — uploads stand alone).
    from app.providers.images.base import ImageGenerationRequest
    from app.providers.images.mock import MockImageProvider

    png = MockImageProvider().generate(ImageGenerationRequest(prompt="upload", aspect_ratio="1:1")).image_bytes

    response = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/upload",
        files={"file": ("cover.png", png, "image/png")},
        data={"actor": "editor-1"},
    )
    assert response.status_code == 201
    asset = response.json()
    assert asset["source"] == "manual_upload"
    assert asset["original_filename"] == "cover.png"
    brief_after = client.get(f"/api/v1/visual-briefs/{brief['id']}").json()
    assert brief_after["status"] == "uploaded"

    # The stored bytes round-trip through the asset library.
    download = client.get(f"/api/v1/assets/{asset['id']}/file")
    assert download.status_code == 200
    assert download.content == png


def test_upload_rejects_bad_type_and_magic(client, item, tmp_path, monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "editor-1"}).json()

    wrong_type = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/upload",
        files={"file": ("payload.exe", b"MZfake", "application/octet-stream")},
    )
    assert wrong_type.status_code == 422

    lying_type = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/upload",
        files={"file": ("fake.png", b"not-a-png", "image/png")},
    )
    assert lying_type.status_code == 422


def test_asset_selection_is_exclusive(client, item, mock_provider_config, tmp_path, monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "editor-1"}).json()
    first = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/generate",
        json={"approved_prompt": brief["prompt_text"], "actor": "reviewer-1"},
    ).json()
    second = client.post(
        f"/api/v1/content-items/{item.id}/visual-brief",
        json={"actor": "editor-1"},
    ).json()
    second_asset = client.post(
        f"/api/v1/visual-briefs/{second['id']}/generate",
        json={"approved_prompt": second["prompt_text"], "actor": "reviewer-1"},
    ).json()

    client.post(f"/api/v1/assets/{first['id']}/select")
    client.post(f"/api/v1/assets/{second_asset['id']}/select")
    assets = client.get(f"/api/v1/content-items/{item.id}/assets").json()
    selected = [asset for asset in assets if asset["is_selected"]]
    assert len(selected) == 1
    assert selected[0]["id"] == second_asset["id"]


def test_editing_approved_prompt_revokes_approval(client, item, mock_provider_config) -> None:
    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "editor-1"}).json()
    client.post(
        f"/api/v1/visual-briefs/{brief['id']}/approve-prompt",
        json={"approved_prompt": brief["prompt_text"], "approver": "reviewer-1"},
    )
    edited = client.patch(
        f"/api/v1/visual-briefs/{brief['id']}/prompt",
        json={"prompt_text": f"{brief['prompt_text']} ویرایش‌شده", "actor": "editor-1"},
    )
    assert edited.status_code == 200
    body = edited.json()
    assert body["status"] in {"draft", "prompt_ready"}
    assert body["approved_prompt"] is None


def test_openrouter_provider_can_be_configured_without_storing_secrets(client) -> None:
    response = client.post(
        "/api/v1/settings/image-providers",
        json={
            "name": "openrouter",
            "provider_type": "openrouter_images",
            "base_url": "",
            "model_name": "",
            "api_key_env_var": "OPENROUTER_API_KEY",
            "extra_settings": {
                "referrer": "https://cafetadris.example",
                "title": "CaféTadris",
                "api_key": "must-not-be-stored",
            },
            "is_active": False,
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["provider_type"] == "openrouter_images"
    assert payload["base_url"] == "https://openrouter.ai/api/v1"
    assert payload["model_name"] == "google/gemini-2.5-flash-image"
    assert payload["extra_settings"] == {
        "referrer": "https://cafetadris.example",
        "title": "CaféTadris",
    }

    updated = client.put(
        f"/api/v1/settings/image-providers/{payload['id']}",
        json={"extra_settings": {"title": "New title", "token": "nope"}},
    )
    assert updated.status_code == 200
    assert updated.json()["extra_settings"] == {"title": "New title"}
