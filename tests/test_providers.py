"""External OpenAI-compatible provider registry tests (no network)."""
import json

import pytest

from llm_edge_runtime.providers import ProviderStore


def test_provider_crud_and_masking(tmp_path):
    store = ProviderStore(tmp_path / "providers.json")
    assert store.list() == []

    saved = store.upsert({
        "name": "OpenRouter",
        "base_url": "https://openrouter.ai/api/",
        "model": "openai/gpt-4o-mini",
        "api_key": "sk-secret",
    })
    assert saved["id"] == "openrouter"
    assert saved["api_key_set"] is True
    assert "api_key" not in saved
    assert saved["base_url"] == "https://openrouter.ai/api"

    # Secret is persisted but never returned by list().
    on_disk = json.loads((tmp_path / "providers.json").read_text())
    assert on_disk["providers"][0]["api_key"] == "sk-secret"
    assert all("api_key" not in p for p in store.list())

    # Update without a new key keeps the stored one.
    store.upsert({"id": "openrouter", "name": "OpenRouter 2", "base_url": "https://openrouter.ai/api", "model": "openai/gpt-4o"})
    raw = store.raw("openrouter")
    assert raw["name"] == "OpenRouter 2"
    assert raw["api_key"] == "sk-secret"

    assert store.match_model("openai/gpt-4o")["id"] == "openrouter"
    assert store.match_model("something-else") is None

    assert store.delete("openrouter") is True
    assert store.delete("openrouter") is False
    assert store.list() == []


def test_provider_validation_and_reload(tmp_path):
    path = tmp_path / "providers.json"
    store = ProviderStore(path)
    with pytest.raises(ValueError):
        store.upsert({"name": "Bad", "base_url": "ftp://example.com", "model": "m"})
    with pytest.raises(ValueError):
        store.upsert({"name": "Bad", "base_url": "https://user:pass@example.com", "model": "m"})
    with pytest.raises(ValueError):
        store.upsert({"name": "No model", "base_url": "https://example.com"})

    store.upsert({"name": "Local", "base_url": "http://127.0.0.1:1234", "model": "local-model"})
    reloaded = ProviderStore(path)
    assert [p["model"] for p in reloaded.list()] == ["local-model"]
