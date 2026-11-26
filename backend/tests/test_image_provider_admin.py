"""Phase 7: image provider administration (workflow A + B).

Super-Admin manages providers in-site: CRUD, one deployment default, a
connection test and a model list — while the API key itself stays in the
named environment variable and never appears in any response. Workflow A
(manual upload) and workflow B (generation) keep converging on the same
review gate: prompt approval, then human asset selection.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import select

from app.models.intelligence import ImageProviderConfig
from app.services.visual import VisualService
from tests.conftest import _headers

BASE = "/api/v1/settings/image-providers"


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
            model_name="mock",
            api_key_env_var="UNUSED_KEY",
            is_active=True,
            is_default=True,
            models=["mock", "mock-hd"],
        )
    )
    db.commit()
    return db.scalar(select(ImageProviderConfig).where(ImageProviderConfig.name == "mock-provider"))


# ------------------------------------------------------------------- CRUD + RBAC


def test_create_read_update_delete_lifecycle(rbac_client, monkeypatch) -> None:
    client, tokens, _ = rbac_client
    admin = _headers(tokens["admin"])
    monkeypatch.setenv("PHASE7_TEST_KEY", "sk-something-secret")

    created = client.post(
        BASE,
        json={
            "name": "openai-main",
            "provider_type": "openai_images",
            "base_url": "https://api.example.com/v1",
            "model_name": "image-1",
            "api_key_env_var": "PHASE7_TEST_KEY",
            "models": ["image-1", "image-1-hd"],
            "is_active": True,
        },
        headers=admin,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["key_configured"] is True  # env var exists; the value never comes back
    assert body["models"] == ["image-1", "image-1-hd"]
    assert body["is_default"] is False
    assert body["is_active"] is True
    assert "sk-something-secret" not in created.text

    updated = client.put(
        f"{BASE}/{body['id']}",
        json={"model_name": "image-2", "models": ["image-2"]},
        headers=admin,
    )
    assert updated.status_code == 200
    assert updated.json()["model_name"] == "image-2"
    assert updated.json()["models"] == ["image-2"]

    deleted = client.delete(f"{BASE}/{body['id']}", headers=admin)
    assert deleted.status_code == 204
    listed = client.get(BASE, headers=admin)
    assert all(row["name"] != "openai-main" for row in listed.json())


def test_writes_require_admin_and_list_is_editor_visible(rbac_client) -> None:
    client, tokens, _ = rbac_client
    editor = _headers(tokens["ai"])
    body = {
        "name": "nope",
        "provider_type": "mock",
        "base_url": "unused",
        "model_name": "mock",
    }
    assert client.post(BASE, json=body, headers=editor).status_code == 403
    assert client.put(f"{BASE}/00000000-0000-0000-0000-000000000000", json={}, headers=editor).status_code == 403
    assert client.delete(f"{BASE}/00000000-0000-0000-0000-000000000000", headers=editor).status_code == 403
    assert client.post(f"{BASE}/00000000-0000-0000-0000-000000000000/test", headers=editor).status_code == 403
    # Reading the catalog is editor-visible.
    assert client.get(BASE, headers=editor).status_code == 200


# --------------------------------------------------------------- default + test


def test_only_one_default_and_default_is_always_active(rbac_client) -> None:
    client, tokens, _ = rbac_client
    admin = _headers(tokens["admin"])

    first = client.post(
        BASE,
        json={"name": "p1", "provider_type": "mock", "base_url": "unused", "model_name": "mock", "is_active": True},
        headers=admin,
    ).json()
    second = client.post(
        BASE,
        json={"name": "p2", "provider_type": "mock", "base_url": "unused", "model_name": "mock", "is_active": True},
        headers=admin,
    ).json()

    assert client.post(f"{BASE}/{first['id']}/default", headers=admin).status_code == 200
    rows = {row["name"]: row for row in client.get(BASE, headers=admin).json()}
    assert rows["p1"]["is_default"] is True
    assert rows["p2"]["is_default"] is False

    # Moving the default to p2 clears it from p1 and activates p2.
    moved = client.put(f"{BASE}/{second['id']}", json={"is_default": True}, headers=admin)
    assert moved.status_code == 200
    rows = {row["name"]: row for row in client.get(BASE, headers=admin).json()}
    assert rows["p1"]["is_default"] is False
    assert rows["p2"]["is_default"] is True
    assert rows["p2"]["is_active"] is True


def test_connection_probe_mock_ok_and_missing_key_reported(db, seeded) -> None:
    """mock succeeds locally; a real provider without its env var fails with
    a message that names the env var but never leaks any value."""
    service = VisualService(db)
    mock_row = ImageProviderConfig(
        name="probe-mock",
        provider_type="mock",
        base_url="unused",
        model_name="mock",
        api_key_env_var="UNUSED_KEY",
        is_active=True,
    )
    db.add(mock_row)
    real_row = ImageProviderConfig(
        name="probe-openai",
        provider_type="openai_images",
        base_url="https://api.example.com/v1",
        model_name="image-1",
        api_key_env_var="PHASE7_MISSING_KEY",
        is_active=False,
    )
    db.add(real_row)
    db.commit()

    ok_result = service.test_provider_config(mock_row.id)
    assert ok_result["ok"] is True
    assert ok_result["error"] is None
    db.expire_all()
    assert db.get(ImageProviderConfig, mock_row.id).last_tested_at is not None

    fail_result = service.test_provider_config(real_row.id)
    assert fail_result["ok"] is False
    assert "PHASE7_MISSING_KEY" in fail_result["error"]
    assert fail_result["error"].count("sk-") == 0


def test_models_endpoint_falls_back_to_configured_list(db, seeded, monkeypatch) -> None:
    """Live model listing fails → the admin's saved list is the fallback."""
    from app.core.errors import ProviderError

    service = VisualService(db)
    row = ImageProviderConfig(
        name="models-openai",
        provider_type="openai_images",
        base_url="https://api.example.com/v1",
        model_name="image-1",
        api_key_env_var="PHASE7_MISSING_KEY",
        is_active=True,
        models=["image-1", "image-1-hd"],
    )
    db.add(row)
    db.commit()

    monkeypatch.setenv("PHASE7_MISSING_KEY", "sk-test")

    def boom(*args, **kwargs):
        raise ProviderError("unreachable")

    monkeypatch.setattr(VisualService, "_probe_models_endpoint", boom)
    result = service.list_provider_models(row.id)
    assert result == {"models": ["image-1", "image-1-hd"], "source": "configured"}


def test_missing_key_is_never_returned_by_the_api(rbac_client, mock_provider_config) -> None:
    client, tokens, _ = rbac_client
    response = client.get(BASE, headers=_headers(tokens["admin"]))
    assert response.status_code == 200
    row = next(item for item in response.json() if item["name"] == "mock-provider")
    assert row["api_key_env_var"] == "UNUSED_KEY"
    assert row["key_configured"] is (os.environ.get("UNUSED_KEY", "").strip() != "")
    assert all("key" not in k or k == "api_key_env_var" or k == "key_configured" for k in row)


# ------------------------------------------ workflow A + B converge on the gate


def test_generation_uses_the_default_provider_row(client, item, db, monkeypatch) -> None:
    """Two rows: the explicitly chosen default wins over creation order."""
    chosen: list[str] = []
    original = VisualService._active_provider_config

    def spy(self):
        config = original(self)
        chosen.append(config.name)
        return config

    monkeypatch.setattr(VisualService, "_active_provider_config", spy)

    first = ImageProviderConfig(
        name="gen-first",
        provider_type="mock",
        base_url="unused",
        model_name="mock-a",
        api_key_env_var="UNUSED_KEY",
        is_active=True,
    )
    second = ImageProviderConfig(
        name="gen-second",
        provider_type="mock",
        base_url="unused",
        model_name="mock-b",
        api_key_env_var="UNUSED_KEY",
        is_active=True,
    )
    db.add_all([first, second])
    db.commit()

    # The deployment default is the *second* row, not the first-created one.
    service = VisualService(db)
    service.set_default_provider_config(second.id, actor="tester")

    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "tester"}).json()
    approved = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/approve-prompt",
        json={"approved_prompt": brief["prompt_text"], "approver": "tester"},
    )
    assert approved.status_code == 200, approved.text

    generated = client.post(f"/api/v1/visual-briefs/{brief['id']}/generate", json={"actor": "tester"})
    assert generated.status_code == 201, generated.text
    assert chosen == ["gen-second"]


def test_upload_and_generated_share_one_asset_list(client, item, mock_provider_config, tmp_path, monkeypatch) -> None:
    """Workflow A (upload) and workflow B (generation) both land in the same
    review queue with explicit provenance."""
    from app.core.config import get_settings
    from app.providers.images.base import ImageGenerationRequest
    from app.providers.images.mock import MockImageProvider

    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    png = MockImageProvider().generate(ImageGenerationRequest(prompt="upload", aspect_ratio="1:1")).image_bytes

    brief = client.post(f"/api/v1/content-items/{item.id}/visual-brief", json={"actor": "tester"}).json()

    # Workflow B: generation requires the approved prompt (human gate).
    approved = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/approve-prompt",
        json={"approved_prompt": brief["prompt_text"], "approver": "tester"},
    )
    assert approved.status_code == 200, approved.text
    generated = client.post(f"/api/v1/visual-briefs/{brief['id']}/generate", json={"actor": "tester"})
    assert generated.status_code == 201, generated.text

    # Workflow A: manual upload stands alone with the same storage/validation.
    uploaded = client.post(
        f"/api/v1/visual-briefs/{brief['id']}/upload",
        files={"file": ("cover.png", png, "image/png")},
        data={"actor": "tester"},
    )
    assert uploaded.status_code == 201, uploaded.text

    assets = client.get(f"/api/v1/content-items/{item.id}/assets").json()
    by_source = {asset["source"]: asset for asset in assets}
    assert set(by_source) == {"generated", "manual_upload"}
    assert by_source["manual_upload"]["original_filename"] == "cover.png"
    assert by_source["generated"]["prompt_used"]
    assert by_source["generated"]["provider"] == "mock"
