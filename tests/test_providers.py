"""External OpenAI-compatible provider registry tests (no network)."""
import io
import json
import os
import stat
import urllib.error

import pytest

import llm_edge_runtime.providers as providers_mod
from llm_edge_runtime.providers import ProviderStore, probe_provider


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


def test_provider_corrupt_file_recovers(tmp_path):
    path = tmp_path / "providers.json"
    path.write_text("not json {{", "utf-8")
    assert ProviderStore(path).list() == []

    # Entries missing id/base_url are filtered out, not crash the load.
    path.write_text(json.dumps({"providers": [{"id": "x"}, {"base_url": "https://e.com"}]}), "utf-8")
    assert ProviderStore(path).list() == []

    # A bare list root (legacy shape) still loads.
    path.write_text(json.dumps([{"id": "a", "base_url": "https://e.com", "model": "m"}]), "utf-8")
    assert [p["id"] for p in ProviderStore(path).list()] == ["a"]


def test_provider_delete_missing_does_not_rewrite(tmp_path):
    path = tmp_path / "providers.json"
    store = ProviderStore(path)
    store.upsert({"name": "Keep", "base_url": "https://example.com", "model": "m"})
    before = path.read_bytes()
    assert store.delete("does-not-exist") is False
    assert path.read_bytes() == before


def test_provider_api_key_clear_and_empty_match(tmp_path):
    store = ProviderStore(tmp_path / "providers.json")
    store.upsert({"name": "P", "base_url": "https://example.com", "model": "m", "api_key": "sk-1"})
    assert store.raw("p")["api_key"] == "sk-1"

    # An explicit empty string clears the stored key (omitting it preserves it,
    # which test_provider_crud_and_masking already covers).
    updated = store.upsert({"id": "p", "name": "P", "base_url": "https://example.com", "model": "m", "api_key": ""})
    assert updated["api_key_set"] is False
    assert "api_key" not in store.raw("p")

    assert store.match_model("") is None
    assert store.match_model("   ") is None
    assert store.match_model("m")["id"] == "p"


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_provider_file_mode_and_slug(tmp_path):
    path = tmp_path / "providers.json"
    store = ProviderStore(path)
    saved = store.upsert({"name": "LM Studio (Local)", "base_url": "http://127.0.0.1:1234", "model": "lm-model"})
    assert saved["id"] == "lm-studio-local"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


class _FakeResponse:
    def __init__(self, payload: bytes):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, _n=-1):
        return self._payload


def test_probe_provider_success_and_error_paths(monkeypatch):
    def ok_urlopen(req, timeout=0):
        body = json.dumps({"data": [{"id": "gpt-x"}, {"id": "gpt-y"}, {"nope": 1}]}).encode()
        return _FakeResponse(body)

    monkeypatch.setattr(providers_mod.urllib.request, "urlopen", ok_urlopen)
    out = probe_provider("https://provider.example.com/v1/", api_key="sk-test")
    assert out["ok"] is True
    assert out["models"] == ["gpt-x", "gpt-y"]
    assert out["latency_ms"] >= 0

    def unauthorized(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":"bad key"}'))

    monkeypatch.setattr(providers_mod.urllib.request, "urlopen", unauthorized)
    out = probe_provider("https://provider.example.com", api_key="wrong")
    assert out["ok"] is False
    assert "HTTP 401" in out["error"] and "check the API key" in out["error"]

    def unreachable(req, timeout=0):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(providers_mod.urllib.request, "urlopen", unreachable)
    out = probe_provider("https://provider.example.com")
    assert out["ok"] is False
    assert out["error"].startswith("Cannot reach")

    def bad_json(req, timeout=0):
        return _FakeResponse(b"not json at all")

    monkeypatch.setattr(providers_mod.urllib.request, "urlopen", bad_json)
    out = probe_provider("https://provider.example.com")
    assert out["ok"] is False
    assert out["error"]


def test_probe_provider_rejects_malformed_payload_shapes(monkeypatch):
    def respond_with(payload):
        def urlopen(req, timeout=0):
            return _FakeResponse(json.dumps(payload).encode())
        return urlopen

    monkeypatch.setattr(providers_mod.urllib.request, "urlopen", respond_with(["not", "an", "object"]))
    out = probe_provider("https://provider.example.com")
    assert out["ok"] is False and out["models"] == []
    assert "JSON object" in out["error"]

    monkeypatch.setattr(providers_mod.urllib.request, "urlopen", respond_with({"data": {"id": "gpt-x"}}))
    out = probe_provider("https://provider.example.com")
    assert out["ok"] is False and out["models"] == []
    assert "'data' must be a list" in out["error"]


def test_provider_save_tolerates_chmod_failure(tmp_path, monkeypatch):
    # Restricting the file to 0600 is best-effort: filesystems that reject
    # chmod must not turn a successful save into a failure.
    def raising_chmod(self, *args, **kwargs):
        raise OSError("chmod unsupported")

    monkeypatch.setattr(providers_mod.Path, "chmod", raising_chmod)
    store = ProviderStore(tmp_path / "providers.json")
    saved = store.upsert({"name": "P", "base_url": "https://example.com", "model": "m"})
    assert saved["id"] == "p"
    assert ProviderStore(tmp_path / "providers.json").list()[0]["model"] == "m"


def test_provider_api_key_persistence_and_masking(tmp_path):
    """Verify API keys are persisted but masked in list() output."""
    store = ProviderStore(tmp_path / "providers.json")
    
    # Add a provider with a secret key
    saved = store.upsert({
        "name": "TestProvider",
        "base_url": "https://api.test.com",
        "model": "test-model",
        "api_key": "sk-super-secret-key-12345"
    })
    provider_id = saved.get("id", "test-provider")
    
    # Raw storage should have the key
    raw = store.raw(provider_id)
    assert raw is not None, f"Provider with id '{provider_id}' not found"
    assert raw["api_key"] == "sk-super-secret-key-12345"
    
    # list() should mask the key
    listed = store.list()
    assert listed[0]["api_key_set"] is True
    assert "api_key" not in listed[0]
    
    # Updating without api_key should preserve existing key
    updated = store.upsert({
        "id": provider_id,
        "name": "TestProvider Updated",
        "base_url": "https://api.test.com",
        "model": "test-model-v2"
    })
    assert updated["api_key_set"] is True
    assert store.raw(provider_id)["api_key"] == "sk-super-secret-key-12345"
