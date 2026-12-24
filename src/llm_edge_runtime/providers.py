"""External OpenAI-compatible provider registry.

Users can point LLM Edge Runtime at any remote or self-hosted endpoint that
speaks the OpenAI API (OpenAI, Azure OpenAI gateways, OpenRouter, Groq,
Together, Fireworks, LM Studio, LocalAI, a company gateway, ...). Providers are
stored locally in ``providers.json`` next to the chat database; API keys never
leave the machine and are only masked in API responses.

Routing is per request: the web UI sends ``model`` with every completion, and
the server matches it against the registry before falling back to the local
backend. That means the same running instance can serve the local 1.5B model
and remote models side by side.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Optional

_PROVIDER_ID_RE = re.compile(r"[^a-z0-9]+")


def _slug(value: str) -> str:
    return _PROVIDER_ID_RE.sub("-", (value or "").strip().lower()).strip("-")[:48]


def _clean_base_url(value: str) -> str:
    url = (value or "").strip().rstrip("/")
    if not re.match(r"^https?://", url, re.I):
        raise ValueError("Base URL must start with http:// or https://")
    if "@" in url.split("://", 1)[-1].split("/", 1)[0]:
        raise ValueError("Base URL must not embed credentials; use the API key field.")
    return url


class ProviderStore:
    """Thread-safe, file-backed registry of OpenAI-compatible providers."""

    def __init__(self, path: str | Path = "") -> None:
        self.path = Path(path) if path else Path.home() / ".llm-edge-runtime" / "providers.json"
        self._lock = threading.Lock()
        self._items: list[dict[str, Any]] = []
        self._load()

    # -- persistence -----------------------------------------------------
    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text("utf-8"))
            items = raw.get("providers") if isinstance(raw, dict) else raw
            if isinstance(items, list):
                self._items = [p for p in items if isinstance(p, dict) and p.get("id") and p.get("base_url")]
        except (OSError, ValueError):
            self._items = []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"providers": self._items}, indent=2), "utf-8")
        tmp.replace(self.path)
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    # -- public API ------------------------------------------------------
    @staticmethod
    def mask(provider: dict[str, Any]) -> dict[str, Any]:
        out = {k: v for k, v in provider.items() if k != "api_key"}
        out["api_key_set"] = bool(provider.get("api_key"))
        return out

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self.mask(p) for p in self._items]

    def raw(self, provider_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            return next((p for p in self._items if p.get("id") == provider_id), None)

    def match_model(self, model: str) -> Optional[dict[str, Any]]:
        name = (model or "").strip()
        if not name:
            return None
        with self._lock:
            return next((p for p in self._items if p.get("model") == name), None)

    def upsert(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        base_url = _clean_base_url(str(payload.get("base_url") or ""))
        model = str(payload.get("model") or "").strip()
        if not model:
            raise ValueError("Model name is required (the id the provider expects).")
        api_key = str(payload.get("api_key") or "").strip()
        provider_id = str(payload.get("id") or "").strip() or _slug(name) or uuid.uuid4().hex[:10]
        with self._lock:
            existing = next((p for p in self._items if p.get("id") == provider_id), None)
            if existing is None:
                existing = {"id": provider_id, "created_at": time.time()}
                self._items.append(existing)
            existing.update({
                "name": name or model,
                "base_url": base_url,
                "model": model,
                "kind": str(payload.get("kind") or "openai"),
                "updated_at": time.time(),
            })
            if api_key:
                existing["api_key"] = api_key
            elif "api_key" in payload and payload.get("api_key") == "":
                existing.pop("api_key", None)
            self._save()
            return self.mask(existing)

    def delete(self, provider_id: str) -> bool:
        with self._lock:
            before = len(self._items)
            self._items = [p for p in self._items if p.get("id") != provider_id]
            changed = len(self._items) != before
            if changed:
                self._save()
            return changed


def probe_provider(base_url: str, api_key: str = "", timeout: float = 8.0) -> dict[str, Any]:
    """Ping a provider's ``/v1/models`` and list what it serves."""
    url = _clean_base_url(base_url) + "/v1/models"
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    started = time.perf_counter()
    try:
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read(4 * 1024 * 1024).decode("utf-8", "replace") or "{}")
        if not isinstance(body, dict):
            return {"ok": False, "models": [], "latency_ms": 0.0, "error": "Unexpected response: expected a JSON object"}
        data = body.get("data", [])
        if not isinstance(data, list):
            return {"ok": False, "models": [], "latency_ms": 0.0, "error": "Unexpected response: 'data' must be a list"}
        models = [str(m.get("id", "")) for m in data if isinstance(m, dict) and m.get("id")]
        return {"ok": True, "models": models, "latency_ms": round((time.perf_counter() - started) * 1000, 1), "error": ""}
    except urllib.error.HTTPError as exc:
        detail = exc.read(512).decode("utf-8", "replace")
        hint = " — check the API key" if exc.code in (401, 403) else ""
        return {"ok": False, "models": [], "latency_ms": 0.0, "error": f"HTTP {exc.code}{hint}: {detail[:160]}"}
    except urllib.error.URLError as exc:
        return {"ok": False, "models": [], "latency_ms": 0.0, "error": f"Cannot reach {url}: {getattr(exc, 'reason', exc)}"}
    except (ValueError, json.JSONDecodeError) as exc:
        return {"ok": False, "models": [], "latency_ms": 0.0, "error": str(exc)}
