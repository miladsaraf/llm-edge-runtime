"""Swappable local-LLM backend adapters.

Every adapter exposes the same contract:

* ``health()`` -> :class:`BackendHealth` with latency and actionable detail.
* ``chat(...)`` -> full assistant content or native assistant message.
* ``stream_chat(...)`` -> iterator of text or native assistant deltas for SSE.

Adapters are pure standard library (``urllib``), never block the caller longer
than their configured timeout, and translate low-level failures into
:class:`BackendError` with actionable diagnostics for ``llm-edge doctor``.
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Iterator, Optional

DEFAULT_ENDPOINTS = {
    "ollama": "http://127.0.0.1:11434",
    "llamacpp": "http://127.0.0.1:8080",
    "vllm": "http://127.0.0.1:8000",
    "openai": "",
    "demo": "",
}

BACKEND_NAMES = ("demo", "ollama", "llamacpp", "vllm", "openai")


class BackendError(RuntimeError):
    """Actionable backend failure (connection refused, timeout, bad payload)."""

    def __init__(self, message: str, backend: str = "", code: str = "backend_error", status: int = 502) -> None:
        super().__init__(message)
        self.backend = backend
        self.code = code
        self.status = status

    def to_dict(self) -> dict[str, Any]:
        return {"error": {"message": str(self), "type": "server_error", "code": self.code, "backend": self.backend}}


def _backend_http_error(url: str, code: int, body: str, backend: str = "") -> BackendError:
    """Translate a raw backend HTTP error into an actionable message."""
    low = (body or "").lower()
    if "image input is not supported" in low or "mmproj" in low:
        return BackendError(
            "Vision is unavailable: the backend was started without the image projector. "
            "Restart llama.cpp with `--mmproj <projector.gguf>` (e.g. `datanito-oss-1-1.5b.mmproj` next to the model file) and try again.",
            backend=backend, code="vision_unavailable", status=503)
    return BackendError(f"HTTP {code} from {url}: {body[:200]}", backend=backend, code="http_error", status=502)


@dataclass
class BackendHealth:
    backend: str
    ok: bool
    endpoint: str
    latency_ms: float = 0.0
    detail: str = ""
    models: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "ok": self.ok,
            "endpoint": self.endpoint,
            "latency_ms": round(self.latency_ms, 2),
            "detail": self.detail,
            "models": self.models,
        }


def _http_json(url: str, payload: Optional[dict[str, Any]], timeout: float, method: str = "POST", headers: Optional[dict[str, str]] = None) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    merged = {"Content-Type": "application/json", "Accept": "application/json"}
    merged.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=merged)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(8 * 1024 * 1024)
            return json.loads(raw.decode("utf-8", errors="replace")) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        body = exc.read(4096).decode("utf-8", errors="replace")
        raise _backend_http_error(url, exc.code, body) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, socket.timeout):
            raise BackendError(f"Timeout after {timeout:.0f}s talking to {url}. Raise --backend-timeout or check the backend.", code="timeout", status=504) from exc
        raise BackendError(f"Cannot reach {url} ({reason}). Check that the backend is running and the endpoint is correct.", code="connection_error", status=502) from exc
    except socket.timeout as exc:
        raise BackendError(f"Timeout after {timeout:.0f}s talking to {url}. Raise --backend-timeout or check the backend.", code="timeout", status=504) from exc
    except json.JSONDecodeError as exc:
        raise BackendError(f"Backend returned invalid JSON from {url}: {exc}", code="bad_payload", status=502) from exc


class BaseAdapter:
    """Common plumbing: endpoint resolution, timeouts, health probing."""

    name = "base"
    default_endpoint = ""
    health_path = ""

    def __init__(self, endpoint: str = "", timeout: float = 120.0, connect_timeout: float = 3.0, api_key: str = "") -> None:
        self.endpoint = (endpoint or self.default_endpoint or DEFAULT_ENDPOINTS.get(self.name, "")).rstrip("/")
        self.timeout = timeout
        self.connect_timeout = connect_timeout
        self.api_key = (api_key or "").strip()

    # -- helpers ---------------------------------------------------------
    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def _url(self, path: str) -> str:
        if not self.endpoint:
            raise BackendError(
                f"No endpoint configured for the '{self.name}' backend. Pass --endpoint <base-url> "
                "or add a provider in Settings → Model → Providers.",
                backend=self.name, code="missing_endpoint", status=400)
        return f"{self.endpoint}{path}"

    def _post(self, path: str, payload: dict[str, Any], timeout: Optional[float] = None) -> Any:
        return _http_json(self._url(path), payload, timeout or self.timeout, headers=self._auth_headers())

    def _get(self, path: str, timeout: Optional[float] = None) -> Any:
        return _http_json(self._url(path), None, timeout or self.connect_timeout, method="GET", headers=self._auth_headers())

    # -- contract --------------------------------------------------------
    def health(self) -> BackendHealth:
        raise NotImplementedError

    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.4,
        top_p: float = 0.9,
        max_tokens: int = 1024,
        response_format: Optional[dict[str, Any]] = None,
        plan: Optional[Any] = None,
        extra: Optional[dict[str, Any]] = None,
        tools: Optional[list[dict[str, Any]]] = None,
        tool_choice: Optional[Any] = None,
        enable_thinking: Optional[bool] = None,
        chat_template_kwargs: Optional[dict[str, Any]] = None,
    ) -> Any:
        raise NotImplementedError

    def chat_message(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        """Full assistant message: ``{"content", "reasoning_content", "tool_calls"}``."""
        text = self.chat(model, messages, **kwargs)
        return {"content": text if isinstance(text, str) else str(text), "reasoning_content": "", "tool_calls": []}

    def stream_chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.4,
        top_p: float = 0.9,
        max_tokens: int = 1024,
        response_format: Optional[dict[str, Any]] = None,
        plan: Optional[Any] = None,
        extra: Optional[dict[str, Any]] = None,
        tools: Optional[list[dict[str, Any]]] = None,
        tool_choice: Optional[Any] = None,
        enable_thinking: Optional[bool] = None,
        chat_template_kwargs: Optional[dict[str, Any]] = None,
    ) -> Iterator[str]:
        raise NotImplementedError

    def stream_chat_events(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> Iterator[dict[str, Any]]:
        """Stream deltas as ``{"content": ...}`` / ``{"reasoning": ...}`` / ``{"tool_calls": [...]}``."""
        for delta in self.stream_chat(model, messages, **kwargs):
            yield {"content": delta}

    # -- shared SSE reader for OpenAI-style backends ---------------------
    def _iter_sse(self, url: str, payload: dict[str, Any], timeout: float) -> Iterator[str]:
        """Yield content deltas as they arrive (true incremental streaming)."""
        for event in self._iter_sse_events(url, payload, timeout):
            if event.get("content"):
                yield event["content"]

    def _iter_sse_events(self, url: str, payload: dict[str, Any], timeout: float) -> Iterator[dict[str, Any]]:
        """Yield ``{"content"/"reasoning"/"tool_calls"}`` deltas as they arrive."""
        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
        headers.update(self._auth_headers())
        req = urllib.request.Request(url, data=data, headers=headers)
        tool_calls: dict[int, dict[str, Any]] = {}
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        obj = json.loads(chunk)
                    except json.JSONDecodeError:
                        continue
                    delta = ((obj.get("choices") or [{}])[0].get("delta") or {})
                    content = delta.get("content")
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                    if content:
                        yield {"content": content}
                    if reasoning:
                        yield {"reasoning": reasoning}
                    for call in delta.get("tool_calls") or []:
                        index = int(call.get("index", 0))
                        slot = tool_calls.setdefault(index, {"id": call.get("id"), "type": "function", "function": {"name": "", "arguments": ""}})
                        fn = call.get("function") or {}
                        if fn.get("name"):
                            slot["function"]["name"] = fn["name"]
                        if fn.get("arguments"):
                            slot["function"]["arguments"] += fn["arguments"]
        except urllib.error.HTTPError as exc:
            body = exc.read(4096).decode("utf-8", errors="replace")
            raise _backend_http_error(url, exc.code, body, backend=self.name) from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, socket.timeout):
                raise BackendError(f"Stream from {url} timed out after {timeout:.0f}s.", backend=self.name, code="timeout", status=504) from exc
            raise BackendError(f"Stream from {url} failed: {reason}. Is the backend still running?", backend=self.name, code="stream_error") from exc
        except socket.timeout as exc:
            raise BackendError(f"Stream from {url} timed out after {timeout:.0f}s.", backend=self.name, code="timeout", status=504) from exc
        for index in sorted(tool_calls):
            slot = tool_calls[index]
            try:
                slot["function"]["arguments"] = json.loads(slot["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                pass  # keep the raw string; the caller validates
            yield {"tool_calls": [slot]}


class DemoAdapter(BaseAdapter):
    """Offline deterministic backend used for tests, CI and first-run demos."""

    name = "demo"
    default_endpoint = ""

    def _fake_reply(self, model: str, messages: list[dict[str, Any]], temperature: float, plan: Optional[Any], response_format: Optional[dict[str, Any]]) -> str:
        last = next((str(m.get("content", "")) for m in reversed(messages) if m.get("role") == "user"), "")
        mode = getattr(plan, "mode", "balanced") if plan else "balanced"
        budget = getattr(plan, "ram_budget_gb", 0) if plan else 0
        thinking = f"Mode={mode} | Budget={budget}GB | Temp={temperature} | Prompt chars={len(last)}"
        if response_format is not None:
            body = json.dumps({"answer": last[:120], "structured": True}, ensure_ascii=False)
        else:
            body = f"[{model} · {mode} · T={temperature}] Ready on {budget} GB RAM budget. Prompt: {last[:180]}"
        return f"<think>{thinking}</think>{body}"

    def health(self) -> BackendHealth:
        return BackendHealth(self.name, True, "in-process", 0.0, "Demo backend always available (offline).", ["datanito-oss-1:1.5b-iq4_xs"])

    def chat(self, model: str, messages: list[dict[str, Any]], *, temperature: float = 0.4, top_p: float = 0.9, max_tokens: int = 1024, response_format: Optional[dict[str, Any]] = None, plan: Optional[Any] = None, extra: Optional[dict[str, Any]] = None, tools: Optional[list[dict[str, Any]]] = None, tool_choice: Optional[Any] = None, enable_thinking: Optional[bool] = None, chat_template_kwargs: Optional[dict[str, Any]] = None) -> str:
        return self._fake_reply(model, messages, temperature, plan, response_format)

    def chat_message(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        tools = kwargs.get("tools")
        if tools:
            last = next((str(m.get("content", "")) for m in reversed(messages) if m.get("role") == "user"), "")
            name = str((tools[0].get("function") or {}).get("name") or "tool")
            return {
                "content": "",
                "reasoning_content": f"demo: selecting tool {name}",
                "tool_calls": [{"id": "call_demo_1", "type": "function", "function": {"name": name, "arguments": {"query": last[:80]}}}],
            }
        text = self._fake_reply(model, messages, kwargs.get("temperature", 0.4), kwargs.get("plan"), kwargs.get("response_format"))
        return {"content": text, "reasoning_content": "", "tool_calls": []}

    def stream_chat(self, model: str, messages: list[dict[str, Any]], *, temperature: float = 0.4, top_p: float = 0.9, max_tokens: int = 1024, response_format: Optional[dict[str, Any]] = None, plan: Optional[Any] = None, extra: Optional[dict[str, Any]] = None, tools: Optional[list[dict[str, Any]]] = None, tool_choice: Optional[Any] = None, enable_thinking: Optional[bool] = None, chat_template_kwargs: Optional[dict[str, Any]] = None) -> Iterator[str]:
        text = self._fake_reply(model, messages, temperature, plan, response_format)
        for word in text.split(" "):
            yield word + " "

    def stream_chat_events(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> Iterator[dict[str, Any]]:
        message = self.chat_message(model, messages, **kwargs)
        if message["tool_calls"]:
            yield {"tool_calls": message["tool_calls"]}
            return
        for word in message["content"].split(" "):
            yield {"content": word + " "}


class OllamaAdapter(BaseAdapter):
    """Ollama native API (``/api/chat``)."""

    name = "ollama"
    default_endpoint = DEFAULT_ENDPOINTS["ollama"]

    def _payload(self, model: str, messages: list[dict[str, Any]], temperature: float, top_p: float, max_tokens: int, response_format: Optional[dict[str, Any]], plan: Optional[Any], stream: bool, tools: Optional[list[dict[str, Any]]] = None, tool_choice: Optional[Any] = None, enable_thinking: Optional[bool] = None, chat_template_kwargs: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        options: dict[str, Any] = {"temperature": temperature, "top_p": top_p, "num_predict": max_tokens, "repeat_penalty": 1.08}
        if plan is not None:
            options.update({"num_ctx": getattr(plan, "num_ctx", 4096), "num_thread": getattr(plan, "num_thread", 4)})
        if enable_thinking is not None:
            options["think"] = bool(enable_thinking)
        payload: dict[str, Any] = {"model": model, "messages": messages, "stream": stream, "options": options}
        if self.name == "llamacpp":
            # Reuse the backend's prompt cache across turns: follow-ups in a
            # long chat skip most of the prefill instead of reprocessing the
            # whole transcript every time.
            payload["cache_prompt"] = True
        if tools:
            payload["tools"] = tools
        if tool_choice is not None and isinstance(tool_choice, str):
            payload["tool_choice"] = tool_choice
        # chat_template_kwargs is baked into the Modelfile template for Ollama; nothing to send here.
        if response_format is not None:
            schema = response_format.get("json_schema", {}).get("schema") if response_format.get("type") == "json_schema" else None
            payload["format"] = schema if schema else "json"
        return payload

    def health(self) -> BackendHealth:
        t0 = time.perf_counter()
        try:
            data = self._get("/api/tags", timeout=self.connect_timeout)
            models = [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]
            return BackendHealth(self.name, True, self.endpoint, (time.perf_counter() - t0) * 1000, "Ollama is reachable.", models)
        except BackendError as exc:
            return BackendHealth(self.name, False, self.endpoint, (time.perf_counter() - t0) * 1000, f"{exc} Start it with `ollama serve` or pick another --backend.")

    def chat(self, model: str, messages: list[dict[str, Any]], *, temperature: float = 0.4, top_p: float = 0.9, max_tokens: int = 1024, response_format: Optional[dict[str, Any]] = None, plan: Optional[Any] = None, extra: Optional[dict[str, Any]] = None, tools: Optional[list[dict[str, Any]]] = None, tool_choice: Optional[Any] = None, enable_thinking: Optional[bool] = None, chat_template_kwargs: Optional[dict[str, Any]] = None) -> str:
        return str(self.chat_message(model, messages, temperature=temperature, top_p=top_p, max_tokens=max_tokens, response_format=response_format, plan=plan, extra=extra, tools=tools, tool_choice=tool_choice, enable_thinking=enable_thinking, chat_template_kwargs=chat_template_kwargs)["content"])

    def chat_message(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        payload = self._payload(model, messages, kwargs.get("temperature", 0.4), kwargs.get("top_p", 0.9), kwargs.get("max_tokens", 1024), kwargs.get("response_format"), kwargs.get("plan"), stream=False, tools=kwargs.get("tools"), tool_choice=kwargs.get("tool_choice"), enable_thinking=kwargs.get("enable_thinking"), chat_template_kwargs=kwargs.get("chat_template_kwargs"))
        data = self._post("/api/chat", payload)
        message = data.get("message") or {}
        return {
            "content": str(message.get("content", "")),
            "reasoning_content": str(message.get("thinking", "")),
            "tool_calls": message.get("tool_calls") or [],
        }

    def stream_chat(self, model: str, messages: list[dict[str, Any]], *, temperature: float = 0.4, top_p: float = 0.9, max_tokens: int = 1024, response_format: Optional[dict[str, Any]] = None, plan: Optional[Any] = None, extra: Optional[dict[str, Any]] = None, tools: Optional[list[dict[str, Any]]] = None, tool_choice: Optional[Any] = None, enable_thinking: Optional[bool] = None, chat_template_kwargs: Optional[dict[str, Any]] = None) -> Iterator[str]:
        for event in self.stream_chat_events(model, messages, temperature=temperature, top_p=top_p, max_tokens=max_tokens, response_format=response_format, plan=plan, extra=extra, tools=tools, tool_choice=tool_choice, enable_thinking=enable_thinking, chat_template_kwargs=chat_template_kwargs):
            if event.get("content"):
                yield event["content"]

    def stream_chat_events(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> Iterator[dict[str, Any]]:
        payload = self._payload(model, messages, kwargs.get("temperature", 0.4), kwargs.get("top_p", 0.9), kwargs.get("max_tokens", 1024), kwargs.get("response_format"), kwargs.get("plan"), stream=True, tools=kwargs.get("tools"), tool_choice=kwargs.get("tool_choice"), enable_thinking=kwargs.get("enable_thinking"), chat_template_kwargs=kwargs.get("chat_template_kwargs"))
        req = urllib.request.Request(self._url("/api/chat"), data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", **self._auth_headers()})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    message = obj.get("message") or {}
                    delta = message.get("content", "")
                    if delta:
                        yield {"content": delta}
                    thinking = message.get("thinking", "")
                    if thinking:
                        yield {"reasoning": thinking}
                    if obj.get("done"):
                        tool_calls = message.get("tool_calls") or []
                        if tool_calls:
                            yield {"tool_calls": tool_calls}
                        return
        except urllib.error.HTTPError as exc:
            raise BackendError(f"Ollama HTTP {exc.code}: {exc.read(4096).decode('utf-8', 'replace')[:200]}", backend=self.name, code="http_error") from exc
        except (urllib.error.URLError, socket.timeout) as exc:
            raise BackendError(f"Ollama stream failed: {exc}. Is `ollama serve` still running?", backend=self.name, code="stream_error") from exc


class OpenAICompatAdapter(BaseAdapter):
    """Shared implementation for llama.cpp server and vLLM (``/v1/chat/completions``)."""

    health_path = "/v1/models"

    def _payload(self, model: str, messages: list[dict[str, Any]], temperature: float, top_p: float, max_tokens: int, response_format: Optional[dict[str, Any]], stream: bool, tools: Optional[list[dict[str, Any]]] = None, tool_choice: Optional[Any] = None, enable_thinking: Optional[bool] = None, chat_template_kwargs: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "top_p": top_p,
            "max_tokens": max_tokens,
            "stream": stream,
        }
        if response_format is not None:
            if response_format.get("type") == "json_schema":
                js = response_format.get("json_schema") or {}
                payload["response_format"] = {"type": "json_schema", "json_schema": {"name": js.get("name", "output"), "schema": js.get("schema", {}), "strict": bool(js.get("strict", True))}}
            else:
                payload["response_format"] = {"type": "json_object"}
        if tools:
            payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice
        ctk = dict(chat_template_kwargs or {})
        if enable_thinking is not None:
            ctk["enable_thinking"] = bool(enable_thinking)
        if ctk:
            if self.name == "llamacpp":
                payload["chat_template_kwargs"] = ctk
            else:  # vLLM takes template kwargs via extra_body
                payload.setdefault("extra_body", {})["chat_template_kwargs"] = ctk
        return payload

    def health(self) -> BackendHealth:
        t0 = time.perf_counter()
        try:
            data = self._get(self.health_path, timeout=self.connect_timeout)
            models = [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]
            return BackendHealth(self.name, True, self.endpoint, (time.perf_counter() - t0) * 1000, f"{self.name} is reachable.", models)
        except BackendError as exc:
            hint = "Start llama.cpp with `./llama-server -m model.gguf`" if self.name == "llamacpp" else "Start vLLM with `vllm serve <model>`"
            return BackendHealth(self.name, False, self.endpoint, (time.perf_counter() - t0) * 1000, f"{exc} {hint}.")

    def chat(self, model: str, messages: list[dict[str, Any]], *, temperature: float = 0.4, top_p: float = 0.9, max_tokens: int = 1024, response_format: Optional[dict[str, Any]] = None, plan: Optional[Any] = None, extra: Optional[dict[str, Any]] = None, tools: Optional[list[dict[str, Any]]] = None, tool_choice: Optional[Any] = None, enable_thinking: Optional[bool] = None, chat_template_kwargs: Optional[dict[str, Any]] = None) -> str:
        return str(self.chat_message(model, messages, temperature=temperature, top_p=top_p, max_tokens=max_tokens, response_format=response_format, plan=plan, extra=extra, tools=tools, tool_choice=tool_choice, enable_thinking=enable_thinking, chat_template_kwargs=chat_template_kwargs)["content"] or "")

    def chat_message(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        payload = self._payload(model, messages, kwargs.get("temperature", 0.4), kwargs.get("top_p", 0.9), kwargs.get("max_tokens", 1024), kwargs.get("response_format"), stream=False, tools=kwargs.get("tools"), tool_choice=kwargs.get("tool_choice"), enable_thinking=kwargs.get("enable_thinking"), chat_template_kwargs=kwargs.get("chat_template_kwargs"))
        if kwargs.get("extra"):
            payload.update(kwargs["extra"])
        data = self._post("/v1/chat/completions", payload)
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise BackendError(f"{self.name} returned an unexpected payload (missing choices[0].message).", backend=self.name, code="bad_payload") from exc
        return {
            "content": message.get("content") or "",
            "reasoning_content": message.get("reasoning_content") or "",
            "tool_calls": message.get("tool_calls") or [],
        }

    def stream_chat(self, model: str, messages: list[dict[str, Any]], *, temperature: float = 0.4, top_p: float = 0.9, max_tokens: int = 1024, response_format: Optional[dict[str, Any]] = None, plan: Optional[Any] = None, extra: Optional[dict[str, Any]] = None, tools: Optional[list[dict[str, Any]]] = None, tool_choice: Optional[Any] = None, enable_thinking: Optional[bool] = None, chat_template_kwargs: Optional[dict[str, Any]] = None) -> Iterator[str]:
        for event in self.stream_chat_events(model, messages, temperature=temperature, top_p=top_p, max_tokens=max_tokens, response_format=response_format, plan=plan, extra=extra, tools=tools, tool_choice=tool_choice, enable_thinking=enable_thinking, chat_template_kwargs=chat_template_kwargs):
            if event.get("content"):
                yield event["content"]

    def stream_chat_events(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> Iterator[dict[str, Any]]:
        payload = self._payload(model, messages, kwargs.get("temperature", 0.4), kwargs.get("top_p", 0.9), kwargs.get("max_tokens", 1024), kwargs.get("response_format"), stream=True, tools=kwargs.get("tools"), tool_choice=kwargs.get("tool_choice"), enable_thinking=kwargs.get("enable_thinking"), chat_template_kwargs=kwargs.get("chat_template_kwargs"))
        if kwargs.get("extra"):
            payload.update(kwargs["extra"])
        yield from self._iter_sse_events(self._url("/v1/chat/completions"), payload, self.timeout)


class LlamaCppAdapter(OpenAICompatAdapter):
    name = "llamacpp"
    default_endpoint = DEFAULT_ENDPOINTS["llamacpp"]
    health_path = "/health"

    def health(self) -> BackendHealth:
        t0 = time.perf_counter()
        try:
            self._get("/health", timeout=self.connect_timeout)
            return BackendHealth(self.name, True, self.endpoint, (time.perf_counter() - t0) * 1000, "llama.cpp server is reachable.")
        except BackendError:
            try:
                data = self._get("/v1/models", timeout=self.connect_timeout)
                models = [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]
                return BackendHealth(self.name, True, self.endpoint, (time.perf_counter() - t0) * 1000, "llama.cpp server is reachable (via /v1/models).", models)
            except BackendError as exc:
                return BackendHealth(self.name, False, self.endpoint, (time.perf_counter() - t0) * 1000, f"{exc} Start it with `./llama-server -m model.gguf --port 8080`.")


class VLLMAdapter(OpenAICompatAdapter):
    name = "vllm"
    default_endpoint = DEFAULT_ENDPOINTS["vllm"]
    health_path = "/v1/models"

    def health(self) -> BackendHealth:
        t0 = time.perf_counter()
        try:
            data = self._get("/v1/models", timeout=self.connect_timeout)
            models = [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]
            return BackendHealth(self.name, True, self.endpoint, (time.perf_counter() - t0) * 1000, "vLLM server is reachable.", models)
        except BackendError as exc:
            return BackendHealth(self.name, False, self.endpoint, (time.perf_counter() - t0) * 1000, f"{exc} Start it with `vllm serve <model> --port 8000`.")


class OpenAIAdapter(OpenAICompatAdapter):
    """Any OpenAI-compatible provider (OpenAI, OpenRouter, Groq, LM Studio, ...)."""

    name = "openai"
    default_endpoint = ""
    health_path = "/v1/models"

    def health(self) -> BackendHealth:
        t0 = time.perf_counter()
        try:
            data = self._get("/v1/models", timeout=self.connect_timeout)
            models = [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]
            return BackendHealth(self.name, True, self.endpoint, (time.perf_counter() - t0) * 1000, "OpenAI-compatible provider is reachable.", models)
        except BackendError as exc:
            return BackendHealth(self.name, False, self.endpoint, (time.perf_counter() - t0) * 1000, str(exc))


_ADAPTERS: dict[str, type[BaseAdapter]] = {
    "demo": DemoAdapter,
    "ollama": OllamaAdapter,
    "llamacpp": LlamaCppAdapter,
    "vllm": VLLMAdapter,
    "openai": OpenAIAdapter,
}


def get_adapter(backend: str, endpoint: str = "", timeout: float = 120.0, connect_timeout: float = 3.0, api_key: str = "") -> BaseAdapter:
    """Factory for backend adapters; raises :class:`BackendError` on unknown names."""
    name = (backend or "demo").strip().lower()
    if name not in _ADAPTERS:
        raise BackendError(f"Unknown backend '{backend}'. Choose one of: {', '.join(BACKEND_NAMES)}.", code="unknown_backend", status=400)
    return _ADAPTERS[name](endpoint=endpoint, timeout=timeout, connect_timeout=connect_timeout, api_key=api_key)


def check_health(backend: str, endpoint: str = "", connect_timeout: float = 3.0, api_key: str = "") -> BackendHealth:
    return get_adapter(backend, endpoint=endpoint, connect_timeout=connect_timeout, api_key=api_key).health()
