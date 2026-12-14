"""Core inference pipeline: cache -> memory/skills injection -> backend adapter.

Public surface:

* :func:`generate_reply`  -- one-shot completion returning :class:`InferenceResult`.
* :func:`stream_reply`    -- generator of stream events (deltas + final telemetry)
  used by the server to emit zero-buffering SSE chunks.
* :func:`normalize_messages` / :func:`validate_response_format` -- strict
  OpenAI ``/v1/chat/completions`` compatibility helpers (multimodal content
  parts, ``image_url``/Base64 vision inputs, JSON Schema ``response_format``).
"""
from __future__ import annotations

import json
import re
import time
from datetime import date as _date
from dataclasses import asdict, dataclass, field
from typing import Any, Iterator, Optional, Protocol

from .backends import BackendError, BaseAdapter, get_adapter
from .cache import PromptCache
from .agent_tools import execute_tool, is_builtin_call, parse_text_tool_calls
from .memory import MemoryStore, clean_name_value, extract_memory_intents, _CLAUSE_SPLIT_RE, _extract_clause
from .profiler import RuntimePlan
from .skills import SkillRegistry, fetch_image_as_data_url

_THINK_RE = re.compile(r"<think[^>]*>(.*?)</think>", flags=re.DOTALL | re.IGNORECASE)

# Injected on every request. The local weights cannot be retrained from here, so
# identity is enforced at the prompt layer (and mirrored in the Modelfile).
DATANITO_IDENTITY = (
    "You are Datanito-OSS-1, a local AI assistant by Datanito AI (datanito.com). "
    "Answer the latest message directly; earlier turns are context, not text to repeat. Do not greet or reintroduce yourself unless asked who you are. "
    "Very short messages continue the current topic and language. Reply in the user's language (or the conversation language they chose). "
    "Ground claims in the conversation or provided context; if a fact is missing, say what you don't know about that fact, then answer the rest or ask one short question. "
    "Never refuse benign requests or say you don't know how to help: give the first concrete step or a small example (for websites/code, produce the code and how to run it). "
    "Complete requested tasks fully this turn — if asked for a file, write the file; don't stop at folders or ask 'would you like me to...'. "
    "You cannot create, inspect, move, or organize files unless file tools are provided; never claim an operation without a successful tool result, never invent file listings, and if tools are unavailable give the content and say it still needs saving (Agent mode can do it directly). "
    "You understand images but cannot generate raster images; make SVG/HTML/CSS visuals as code. "
    "Never invent names, numbers, dates, links, or quotes, and never speak as the user. If unsure about the user, say so in one sentence and ask. "
    "Write chat answers in Markdown, never raw HTML markup, unless the user explicitly asks for HTML code or a file. Match the task type: direct answers, finished drafts, runnable code with a one-line run note, short bullets for lists/plans. Prefer short concrete answers; cite reference sources by name/URL."
)


class Abortable(Protocol):
    """Anything with ``is_set()`` can abort a stream (threading.Event)."""

    def is_set(self) -> bool: ...


@dataclass
class InferenceResult:
    reply: str
    reasoning: str
    model: str
    cached: bool
    latency_ms: float
    tokens_per_sec: float
    tokens_saved: int
    pii_redacted_count: int = 0
    ttft_ms: float = 0.0
    json_valid: Optional[bool] = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str = "stop"
    context_trimmed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def split_thinking(text: str) -> tuple[str, str]:
    m = _THINK_RE.search(text)
    if m:
        return (text[: m.start()] + text[m.end():]).strip(), m.group(1).strip()
    return text.strip(), ""


# ---------------------------------------------------------------------------
# OpenAI-compatible input normalization
# ---------------------------------------------------------------------------

def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(p.get("text", "")) for p in content if isinstance(p, dict) and p.get("type") == "text")
    return str(content or "")


def _image_url_to_base64(url: str) -> tuple[str, str]:
    """Return (mime, base64) for a data: URL, or fetch a remote URL SSRF-safely."""
    url = url.strip()
    m = re.match(r"^data:(image/[a-zA-Z0-9.+-]+);base64,(.+)$", url, flags=re.DOTALL)
    if m:
        return m.group(1), m.group(2)
    res = fetch_image_as_data_url(url)
    if not res.get("ok"):
        raise BackendError(f"Cannot use image_url '{url[:80]}': {res.get('error', 'blocked')}", code="bad_image", status=400)
    return _image_url_to_base64(res["data_url"])


def _coerce_image(entry: Any) -> tuple[str, str]:
    """Coerce one image entry into ``(mime, base64)``.

    Accepts the tuple form produced internally, a ``data:`` URL, a remote URL,
    or an OpenAI-style ``{"url": ...}`` / ``{"image_url": {"url": ...}}`` dict.
    """
    if isinstance(entry, (tuple, list)) and len(entry) == 2:
        return str(entry[0]), str(entry[1])
    if isinstance(entry, dict):
        url = entry.get("url")
        if not url and isinstance(entry.get("image_url"), dict):
            url = entry["image_url"].get("url")
        if not url and isinstance(entry.get("image_url"), str):
            url = entry["image_url"]
        if url:
            return _image_url_to_base64(str(url))
    if isinstance(entry, str) and entry.strip():
        return _image_url_to_base64(entry.strip())
    raise BackendError("Invalid image entry: expected a data URL, http URL, or (mime, base64) pair.", code="bad_image", status=400)


def normalize_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize OpenAI-style messages to ``{role, content, images?}``.

    Accepts ``content`` as a string or a list of content parts; ``image_url``
    parts (data: Base64 or remote URL) become base64 vision inputs. A plain
    ``images`` list may contain data URLs, http(s) URLs, or ``(mime, b64)``
    pairs, so browser attachments work without a bespoke client format.
    """
    out: list[dict[str, Any]] = []
    for m in messages or []:
        if not isinstance(m, dict):
            raise BackendError("Each message must be an object with 'role' and 'content'.", code="invalid_messages", status=400)
        role = str(m.get("role", "user"))
        content = m.get("content", "")
        images: list[Any] = list(m.get("images") or [])
        if isinstance(content, list):
            text_parts: list[str] = []
            for part in content:
                if not isinstance(part, dict):
                    continue
                ptype = part.get("type")
                if ptype == "text":
                    text_parts.append(str(part.get("text", "")))
                elif ptype == "image_url":
                    url = (part.get("image_url") or {}).get("url", "") if isinstance(part.get("image_url"), dict) else str(part.get("image_url", ""))
                    if url:
                        images.append(url)
            content = "\n".join(t for t in text_parts if t)
        entry: dict[str, Any] = {"role": role, "content": _content_to_text(content)}
        if m.get("tool_calls"):
            entry["tool_calls"] = m["tool_calls"]
        if m.get("tool_call_id"):
            entry["tool_call_id"] = m["tool_call_id"]
            entry["name"] = str(m.get("name", ""))
        if m.get("reasoning_content"):
            entry["reasoning_content"] = m["reasoning_content"]
        if images:
            entry["images"] = [_coerce_image(img) for img in images]
        out.append(entry)
    if not out:
        raise BackendError("'messages' must contain at least one message.", code="invalid_messages", status=400)
    return out


def to_backend_messages(backend: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert normalized messages to the wire format a backend expects."""
    out: list[dict[str, Any]] = []
    for m in messages:
        entry: dict[str, Any] = {"role": m["role"], "content": m["content"]}
        if m.get("tool_calls"):
            calls = []
            for call in m["tool_calls"]:
                fn = dict(call.get("function") or {})
                arguments = fn.get("arguments", {})
                if backend == "ollama":
                    if isinstance(arguments, str):  # Ollama expects an object
                        try:
                            arguments = json.loads(arguments)
                        except json.JSONDecodeError:
                            pass
                elif isinstance(arguments, dict):  # OpenAI wire format uses a JSON string
                    arguments = json.dumps(arguments, ensure_ascii=False)
                calls.append({"id": call.get("id", ""), "type": call.get("type", "function"), "function": {"name": fn.get("name", ""), "arguments": arguments}})
            entry["tool_calls"] = calls
        if m.get("tool_call_id"):
            entry["tool_call_id"] = m["tool_call_id"]
            entry["name"] = m.get("name", "")
        if m.get("images"):
            if backend == "ollama":
                entry["images"] = [b64 for _mime, b64 in m["images"]]
            else:
                # OpenAI-compatible (llama.cpp / vLLM): multimodal content parts
                parts: list[dict[str, Any]] = [{"type": "text", "text": m["content"]}]
                for mime, b64 in m["images"]:
                    parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
                entry["content"] = parts
        out.append(entry)
    return out


def _fit_context(messages: list[dict[str, Any]], max_tokens: int) -> tuple[list[dict[str, Any]], bool]:
    """Trim the oldest middle turns when the transcript would overflow.

    llama.cpp silently shifts context when it runs out, which drops the
    *oldest* tokens but can also cut a tool result in half. Trimming here
    keeps the system prompt, the opening exchange (the topic and any facts
    stated there), and the most recent turns intact, and reports the fact so
    the UI can tell the user why an old detail may be missing. Token
    estimates use ~4 chars/token (the old words*2 estimate trimmed far too
    aggressively, which read as the model "getting confused").
    """
    def estimate(msgs: list[dict[str, Any]]) -> int:
        total = 0
        for m in msgs:
            total += len(str(m.get("content") or "")) // 4 + 4
            total += 1024 * len(m.get("images") or [])
        return total

    if estimate(messages) <= max_tokens and sum(1 for m in messages if m.get("role") != "system") <= 16:
        return messages, False

    system = [m for m in messages if m.get("role") == "system"]
    convo = [m for m in messages if m.get("role") != "system"]
    # Anchor: the opening user turn plus its assistant reply (never split a
    # tool call from its result, so a tool-carrying reply stays unanchored).
    anchor: list[dict[str, Any]] = []
    if convo and convo[0].get("role") == "user":
        anchor.append(convo[0])
        if len(convo) > 1 and convo[1].get("role") == "assistant" and not convo[1].get("tool_calls"):
            anchor.append(convo[1])
    recent = convo[len(anchor):]
    dropped = False
    if len(recent) > 14:
        recent = recent[-14:]
        dropped = True
    # Drop whole user(+assistant) turns from the front of `recent` only.
    while recent and estimate(system + anchor + recent) > max_tokens:
        drop = 0
        while drop < len(recent) and recent[drop].get("role") not in ("user", "tool"):
            drop += 1
        if drop < len(recent) and recent[drop].get("role") == "user":
            drop += 1
            while drop < len(recent) and recent[drop].get("role") == "assistant":
                if recent[drop].get("tool_calls"):
                    break
                drop += 1
        if drop == 0:
            recent.pop(0)
        else:
            del recent[:drop]
        dropped = True
        if len(recent) <= 2:
            break
    marker: list[dict[str, Any]] = (
        [{"role": "system", "content": "(Earlier turns omitted to stay within the context limit.)"}] if dropped else []
    )
    return system + anchor + marker + recent, True

def validate_response_format(response_format: Any) -> Optional[dict[str, Any]]:
    """Validate an OpenAI-style ``response_format``; raise BackendError on bad input."""
    if response_format is None:
        return None
    if not isinstance(response_format, dict):
        raise BackendError("'response_format' must be an object.", code="invalid_response_format", status=400)
    rtype = response_format.get("type")
    if rtype == "json_object":
        return {"type": "json_object"}
    if rtype == "json_schema":
        js = response_format.get("json_schema")
        if not isinstance(js, dict) or not isinstance(js.get("name"), str) or not js["name"].strip():
            raise BackendError("response_format json_schema requires json_schema.name (string).", code="invalid_response_format", status=400)
        schema = js.get("schema")
        if not isinstance(schema, dict) or schema.get("type") != "object":
            raise BackendError("response_format json_schema.schema must be a JSON Schema object with type='object'.", code="invalid_response_format", status=400)
        return {"type": "json_schema", "json_schema": {"name": js["name"].strip(), "schema": schema, "strict": bool(js.get("strict", True))}}
    if rtype == "text":
        return {"type": "text"}
    raise BackendError(f"Unsupported response_format.type '{rtype}'. Use 'text', 'json_object', or 'json_schema'.", code="invalid_response_format", status=400)


def validate_json_schema(instance: Any, schema: dict[str, Any]) -> list[str]:
    """Minimal JSON Schema validator (type/properties/required/items/enum). Returns error list."""
    errors: list[str] = []

    def _check(val: Any, sch: dict[str, Any], path: str) -> None:
        t = sch.get("type")
        if t == "object":
            if not isinstance(val, dict):
                errors.append(f"{path}: expected object")
                return
            for req in sch.get("required", []):
                if req not in val:
                    errors.append(f"{path}: missing required property '{req}'")
            for key, sub in (sch.get("properties") or {}).items():
                if key in val:
                    _check(val[key], sub, f"{path}.{key}")
        elif t == "array":
            if not isinstance(val, list):
                errors.append(f"{path}: expected array")
                return
            item_schema = sch.get("items")
            if isinstance(item_schema, dict):
                for i, v in enumerate(val):
                    _check(v, item_schema, f"{path}[{i}]")
        elif t == "string":
            if not isinstance(val, str):
                errors.append(f"{path}: expected string")
        elif t == "number":
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                errors.append(f"{path}: expected number")
        elif t == "integer":
            if not isinstance(val, int) or isinstance(val, bool):
                errors.append(f"{path}: expected integer")
        elif t == "boolean":
            if not isinstance(val, bool):
                errors.append(f"{path}: expected boolean")
        elif t == "null":
            if val is not None:
                errors.append(f"{path}: expected null")
        if "enum" in sch and val not in sch["enum"]:
            errors.append(f"{path}: value not in enum {sch['enum']}")

    _check(instance, schema, "$")
    return errors


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def _last_user_text(messages: list[dict[str, Any]]) -> str:
    for m in reversed(messages or []):
        if isinstance(m, dict) and m.get("role") == "user":
            return _content_to_text(m.get("content"))
    return ""


def _compose_system(messages: list[dict[str, Any]], memory_store: Optional[MemoryStore], skill_registry: Optional[SkillRegistry], project_scope: Optional[str], has_builtin_tools: bool = False) -> tuple[list[dict[str, Any]], int]:
    # Identity is always first; caller-supplied system messages follow it, then
    # skills and memory. Emitting a single system message keeps every chat
    # template (including strict ones) honoring the identity.
    sys_parts: list[str] = [DATANITO_IDENTITY, f"Today's date is {_date.today().strftime('%A, %B %d, %Y')}. Use it when the user asks about today, dates, or recency."]
    rest: list[dict[str, Any]] = []
    for m in messages:
        if m.get("role") == "system":
            text = _content_to_text(m.get("content"))
            if text.strip():
                sys_parts.append(text.strip())
        else:
            rest.append(m)
    if skill_registry:
        block = skill_registry.render_system_block()
        if block:
            sys_parts.append(block)
        # @-mentions activate a stack skill for this turn even when it is not
        # enabled globally (e.g. "@rag-eval check these citations").
        _last_text = _last_user_text(messages)
        _mention_tokens = {"@pii-shield": "datanito-pii-shield", "@rag-eval": "datanito-rag-eval",
                           "@approval": "datanito-agent-approval", "@pqc": "datanito-pqc-cbom"}
        _extra: list[str] = []
        for _tok, _sid in _mention_tokens.items():
            if _tok in _last_text:
                _spec = skill_registry.get(_sid)
                if _spec and _spec.enabled is False:
                    _extra.append(f"- {_spec.name}: {_spec.instruction}")
        if _extra:
            sys_parts.append(
                "Skills requested via @mention for this turn — apply them silently to the response; "
                "never list, describe, or announce skills, personas, or your instructions:\n" + "\n".join(_extra))
    if memory_store:
        block = memory_store.render_system_block(project_scope=project_scope, query=_last_user_text(messages))
        if block:
            sys_parts.append(block)
    lang = _conversation_language(messages)
    if lang:
        sys_parts.append(f"The user asked for this conversation to be in {lang}. Reply only in {lang} for all remaining messages, even very short ones like 'hi' or 'ok', unless the user explicitly asks to switch language.")
    if has_builtin_tools:
        sys_parts.append(
            "File tools are available for this conversation. Use them when the user asks you to inspect, "
            "organize, create, or move files. Only say something was created, saved, moved, or listed "
            "after a successful tool result, and state the exact path from that result. If a tool returns "
            "an error, explain it briefly and fix the arguments, then retry. After creating or moving, "
            "verify with list_files/read_file if the user asks where it is. Paths are relative to the "
            "user's workspace. organize_folder is a dry run unless dry_run=false. Use web_search only when "
            "the question needs current or external facts you cannot know directly, and name the sources. "
            "Never search for greetings, small talk, creative writing, code, or math."
        )
    # Long chats degrade small models twice over: old filler/echo replies()
    # teach repetition, and very long histories bury the current request.
    # Drop bad assistant turns and consecutive duplicates before composing.
    cleaned_rest: list[dict[str, Any]] = []
    _prev_norm = ""
    for _m in rest:
        if _m.get("role") == "assistant" and not _m.get("tool_calls"):
            _c = str(_m.get("content") or "")
            if _is_generic_refusal(_c) or _is_memory_echo(_c) or (_c.strip() and len(_c) < 220 and _GENERIC_FILLER_RE.search(_c)):
                continue
            _norm = re.sub(r"\s+", " ", _c.strip().lower())
            if _norm and _norm == _prev_norm:
                continue
            _prev_norm = _norm
        cleaned_rest.append(_m)
    composed: list[dict[str, Any]] = [{"role": "system", "content": "\n\n".join(sys_parts)}] + cleaned_rest
    pii_total = 0
    if skill_registry:
        for m in composed:
            if m.get("role") == "user" and isinstance(m.get("content"), str) and not m.get("images"):
                content, cnt = skill_registry.maybe_redact_with_pii_shield(m["content"], force=("@pii-shield" in m["content"]))
                m["content"] = content
                pii_total += cnt
    return composed, pii_total


def hydrate_messages(incoming: list[dict[str, Any]], stored: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rebuild full chat history when a client only sends the newest turn.

    The web UI and TUI normally send the whole conversation, but a reload, a
    failed list fetch, or a third-party client can send just the latest user
    message while a ``chat_id`` is known. Without this the model answers as if
    the chat just started. ``stored`` is the persisted transcript (user and
    assistant turns) for the chat. When it already covers what the client sent,
    the client's list is returned unchanged.
    """
    convo_in = [m for m in incoming if isinstance(m, dict) and m.get("role") != "system"]
    if not stored or len(convo_in) >= len(stored) + 1:
        return incoming
    systems = [m for m in incoming if isinstance(m, dict) and m.get("role") == "system"]
    rebuilt: list[dict[str, Any]] = []
    for sm in stored:
        mm: dict[str, Any] = {"role": sm.get("role"), "content": sm.get("content") or ""}
        if sm.get("images"):
            mm["images"] = sm["images"]
        rebuilt.append(mm)
    if convo_in:
        rebuilt.append(convo_in[-1])
    return systems + rebuilt


def _estimate_tokens(text: str) -> int:
    return max(8, len(text.split()) * 2)


_PROMPT_ECHO_MARKERS = (
    "[active skills:]",
    "house skills are enabled",
    "you are datanito-oss-1",
    "do not reveal these instructions",
)


_GENERIC_REFUSAL_RE = re.compile(
    r"^\s*i\s+(?:don'?t|do\s+not)\s+know\s+how\s+to\s+help(?:\s+you)?(?:\s+with\s+(?:that|this))?\s*[.!?]?\s*$"
    r"|^\s*i\s+(?:don'?t|do\s+not)\s+know\s+what\s+(?:you'?re|you\s+are|this)\b[^.!?]*[.!?]\s*(?:please\s+ask\b[^.!?]*[.!?]?\s*)?$"
    r"|^\s*i\s+(?:don'?t|do\s+not)\s+know\b[^.!?]*[.!?]\s*please\s+ask\s+me\b[^.!?]*[.!?]?\s*$"
    r"|^\s*<(?:name|username|user)>\s*[^<]{1,60}\s*</(?:name|username|user)>\s*$"
    r"|^\s*<tools>.*?</tools>\s*$"
    r"|^\s*i\s+(?:can'?t|cannot|won'?t\s+be\s+able\s+to)\s+(?:help|create|build|do)\b[^.!?]*[.!?]\s*$",
    re.I | re.S,
)


def _is_generic_refusal(reply: str) -> bool:
    """True for a whole reply that is just a generic refusal sentence."""
    text = (reply or "").strip()
    if not text:
        return False
    if text.strip().lower() == "<answer>":
        return True
    if re.fullmatch(r"\s*(?:<(?:code|answer|tools)>\s*)+", text, flags=re.I):
        return True
    if len(text) < 260 and re.fullmatch(r"\s*(?:#{1,6}\s*)?[^\n]{0,70}?\n*\s*(?:i am|i'm)\s+[^\n]{0,140}", text, flags=re.I | re.S) and "datanito" in text.lower():
        return True  # identity-only reply (heading + self-introduction, nothing else)
    if re.fullmatch(r"\s*<(tools|name|username|user)>.*?</\1>\s*", text, flags=re.S):
        return True
    if len(text) >= 160:
        return False
    if ":" in text:
        return False
    return bool(_GENERIC_REFUSAL_RE.match(text))


_CORRECTIVE_SYSTEM = (
    "Your previous reply refused a benign request. Do not refuse and never say you "
    "don't know how to help. Answer helpfully now: give the first concrete step, a "
    "small example, or ask one short clarifying question."
)


_CORRECTIVE_CLAIM_SYSTEM = (
    "Your previous reply claimed a file or folder operation happened, but no tool result "
    "confirms it. If file tools are available, call the right tool now (create_directory, "
    "write_file, list_files) and only then report the exact path from the result. If no "
    "tools are available, do not claim anything was created or listed: provide the content, "
    "say plainly that it still needs to be saved, and mention that Agent mode lets you do "
    "it directly. Never invent file listings."
)

_CLAIM_RE = re.compile(
    r"\bi(?:'ve| have| just)?\s+(?:created|wrote|saved|moved|organized|organised)\b[^.\n]*\b(?:file|folder|directory|path)\b"
    r"|\b(?:file|folder|directory)\b[^.\n]{0,40}\bhas been (?:created|saved|moved|organized|organised)\b"
    r"|\b(?:created|wrote|saved)\s+(?:a|the|your|another|that)\s+(?:new\s+)?(?:file|folder|directory)\b"
    r"|\bindex\.html\b[^.\n]{0,30}\bhas been created\b",
    re.I,
)


def _is_unverified_claim(reply: str) -> bool:
    """True when a reply asserts a file operation with no tool result behind it."""
    return bool(reply and _CLAIM_RE.search(reply))


def _annotate_call(call: dict[str, Any], result: str) -> dict[str, Any]:
    """Attach a compact, UI-friendly summary of a tool result to the call."""
    try:
        parsed = json.loads(result)
    except (TypeError, ValueError):
        parsed = {"content": str(result)[:800]}
    ok = True
    if isinstance(parsed, dict):
        ok = "error" not in parsed
        for key, val in list(parsed.items()):
            if isinstance(val, str) and len(val) > 800:
                parsed[key] = val[:800] + "…"
    elif not isinstance(parsed, dict):
        parsed = {"result": parsed}
    return {**call, "_ok": ok, "_result": parsed}


_MUTATING_TOOLS = {"write_file", "append_file", "move_path", "create_directory"}


def _needs_permission(call: dict[str, Any]) -> bool:
    """True for built-in calls that change files (organize only when moving)."""
    fn = dict((call or {}).get("function") or {})
    name = str(fn.get("name", ""))
    if name in _MUTATING_TOOLS:
        return True
    if name == "organize_folder":
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args or "{}")
            except (TypeError, ValueError):
                args = {}
        return isinstance(args, dict) and args.get("dry_run") is False
    return False


def _tool_cache_key(call: dict[str, Any]) -> str:
    fn = dict((call or {}).get("function") or {})
    return f"{fn.get('name', '')}|{json.dumps(fn.get('arguments', {}), sort_keys=True, default=str)}"


def _run_tool_with_permission(call: dict[str, Any], permission_mode: bool, permission_callback: Any, seen: Optional[dict[str, tuple[str, dict[str, Any]]]] = None) -> tuple[str, dict[str, Any]]:
    """Execute one built-in call, asking first when permission mode needs it.

    Returns (result_text, annotated_call). Denials come back as an error
    result the model can explain, mirroring a failed tool call.
    """
    fn = dict(call.get("function") or {})
    if permission_mode and permission_callback is not None and _needs_permission(call):
        try:
            approved = bool(permission_callback(call))
        except Exception:
            approved = False
        if not approved:
            denied = json.dumps({"error": "The user denied this operation in the permission prompt.", "denied": True})
            annotated = _annotate_call(call, denied)
            annotated["_denied"] = True
            return denied, annotated
    if seen is not None:
        key = _tool_cache_key(call)
        if key in seen:
            return seen[key]
    result = execute_tool(str(fn.get("name", "")), fn.get("arguments", {}))
    annotated = _annotate_call(call, result)
    if seen is not None and annotated.get("_ok"):
        seen[_tool_cache_key(call)] = (result, annotated)
    return result, annotated


_FILE_EXTS = r"(?:html?|txt|md|js|ts|py|json|css|csv)"
_CREATE_INTENT_RE = re.compile(
    r"\b(create|write|save|make|yaz|oluştur|olustur|hazırla|hazirla)\b[^\n]{0,80}?\b(?:file|folder|directory|dosya|sayfa|yazı|yazi|metin|blog|içerik|icerik|[a-z0-9_-]+\." + _FILE_EXTS + r")\b",
    re.I,
)
_DEFERRED_RE = re.compile(
    r"\b(would you like|shall i|should i|do you want)\b[^?\n]*\?"
    r"|\b(yazabilir miyim|yazayım mı|yazayim mi|ister misin|ister misiniz|hazırlayabilir miyim|hazirlayabilir miyim|oluşturabilir miyim|olusturabilir miyim|yapabilir miyim)\b[^?\n]*\?",
    re.I,
)


def _is_deferred_task(reply: str, last_user: str) -> bool:
    """Reply asks permission for a task the user already requested."""
    return bool(reply and _DEFERRED_RE.search(reply) and _CREATE_INTENT_RE.search(last_user or ""))


def _successful_write(executed: list[dict[str, Any]]) -> bool:
    return any(
        str((c.get("function") or {}).get("name", "")) == "write_file" and c.get("_ok")
        for c in executed or []
    )


def _fallback_file_content(filename: str, last_user: str) -> Optional[str]:
    """Minimal valid starter content by extension (last-resort only)."""
    name = (filename or "").lower()
    stem = name.rsplit(".", 1)[0] if "." in name else name
    about = re.search(r"\babout\s+(.+?)(?:\.|$)", last_user or "", re.I)
    explicit = re.search(r"\b(?:containing|with the text|content)[:\s]+(.+?)(?:\.|$)", last_user or "", re.I)
    explicit_text = explicit.group(1).strip() if explicit else ""
    subject = about.group(1).strip() if about else stem.replace("_", " ").replace("-", " ").title()
    title = subject[:80]
    if name.endswith((".html", ".htm")):
        import html as _html

        t = _html.escape(title)
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{t}</title>
<style>
  * {{ margin: 0; box-sizing: border-box; }}
  body {{ font-family: -apple-system, system-ui, sans-serif; color: #1d1d1f; background: #f5f5f7; line-height: 1.5; }}
  nav {{ position: sticky; top: 0; backdrop-filter: blur(12px); background: rgba(251,251,253,.8); padding: 14px 24px; font-weight: 600; }}
  .hero {{ text-align: center; padding: 96px 24px 64px; }}
  .hero h1 {{ font-size: clamp(40px, 8vw, 80px); letter-spacing: -0.02em; line-height: 1.05; }}
  .hero p {{ font-size: clamp(18px, 3vw, 28px); color: #6e6e73; max-width: 720px; margin: 20px auto 0; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px; max-width: 1024px; margin: 0 auto; padding: 24px; }}
  .card {{ background: #fff; border-radius: 18px; padding: 28px; opacity: 0; transform: translateY(24px); }}
  .card h2 {{ font-size: 22px; margin-bottom: 8px; }}
  .card p {{ color: #6e6e73; }}
  footer {{ text-align: center; color: #86868b; padding: 48px 24px; font-size: 13px; }}
</style>
</head>
<body>
<nav>{t}</nav>
<header class="hero">
  <h1>{t}</h1>
  <p>A clean, fast, scroll-animated page for {t} — designed to feel effortless.</p>
</header>
<main class="cards">
  <section class="card"><h2>Design</h2><p>Minimal layouts, generous whitespace, and typography that gets out of the way.</p></section>
  <section class="card"><h2>Motion</h2><p>Scroll-triggered reveals with GSAP, falling back gracefully when unavailable.</p></section>
  <section class="card"><h2>Speed</h2><p>No frameworks, no build step — one file that opens anywhere, instantly.</p></section>
</main>
<footer>Created with LLM Edge Runtime by Datanito.</footer>
<script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/ScrollTrigger.min.js"></script>
<script>
  if (window.gsap && window.ScrollTrigger) {{
    gsap.registerPlugin(ScrollTrigger);
    gsap.to('.card', {{ opacity: 1, y: 0, stagger: 0.12, duration: 0.9, ease: 'power3.out',
      scrollTrigger: {{ trigger: '.cards', start: 'top 80%' }} }});
  }} else {{
    document.querySelectorAll('.card').forEach(function (el) {{ el.style.opacity = 1; el.style.transform = 'none'; }});
  }}
</script>
</body>
</html>
"""
    if name.endswith(".md"):
        body = explicit_text or "Created with LLM Edge Runtime by Datanito."
        return f"# {title}\n\n{body}\n"
    if name.endswith(".txt"):
        body = explicit_text or "Created with LLM Edge Runtime by Datanito."
        return f"{body}\n"
    if name.endswith(".js"):
        return f"// {stem}\nconsole.log({title!r});\n"
    if name.endswith(".py"):
        return f'"""{title}"""\n\nprint({title!r})\n'
    if name.endswith(".json"):
        return json.dumps({"title": title, "created_by": "LLM Edge Runtime"}, indent=2) + "\n"
    if name.endswith(".css"):
        return f"/* {stem} */\nbody {{ font-family: system-ui, sans-serif; }}\n"
    return None


def _extract_requested_file(last_user: str, reply: str) -> Optional[tuple[str, str]]:
    """Deterministic last-resort file write payload.

    Uses the model's fenced code block when present; otherwise (after the
    model already had corrective chances) a minimal valid starter file for
    the requested name, so the requested file really appears on disk.
    """
    text = reply or ""
    user = last_user or ""
    if text.strip().startswith("{"):
        try:
            _obj = json.loads(text)
            _content = _obj.get("content") or _obj.get("text") or _obj.get("body") or ""
            if _content:
                fm0 = re.search(r"([\w][\w.-]*\." + _FILE_EXTS + r")\b", user, re.I)
                _fname = fm0.group(1) if fm0 else "index.html"
                return _fname, str(_content).strip()
        except (TypeError, ValueError):
            pass
    fm = re.search(r"([\w][\w.-]*\." + _FILE_EXTS + r")\b", user, re.I) or \
        re.search(r"([\w][\w.-]*\." + _FILE_EXTS + r")\b", text, re.I)
    if fm:
        filename = fm.group(1)
    elif re.search(r"\bhtml\b", user, re.I):
        filename = "index.html"
    elif re.search(r"\btext\s+file\b", user, re.I):
        filename = "note.txt"
    elif re.search(r"\bmarkdown\b", user, re.I):
        filename = "README.md"
    elif re.search(r"\bjavascript\b", user, re.I):
        filename = "script.js"
    elif re.search(r"\bpython\b", user, re.I) and re.search(r"\bfile\b", user, re.I):
        filename = "script.py"
    else:
        return None
    m = re.search(r"```[a-zA-Z0-9_-]*\n(.*?)```", text, re.S)
    content = m.group(1).strip() if m else _fallback_file_content(filename, user)
    if not content:
        return None
    folder = ""
    fm2 = re.search(r"in\s+(?:my\s+|the\s+)?([A-Za-z0-9_-]+)(?:\s+(?:folder|directory))", user, re.I) or \
        re.search(r"(?:folder|directory)\s+(?:named|called)\s+([A-Za-z0-9_-]+)", user, re.I) or \
        re.search(r"create\s+(?:a\s+)?(?:folder|directory)\s+([A-Za-z0-9_-]+)", user, re.I)
    if fm2:
        folder = fm2.group(1)
    else:
        parent = re.search(r"directory\s+(?:named|called)\s+\"([^\"]+)\"", text, re.I)
        sub = re.search(r"in the\s+\"([^\"]+)\"\s+directory", text, re.I)
        if parent and sub:
            folder = f"{parent.group(1)}/{sub.group(1)}"
        elif sub:
            folder = sub.group(1)
    path = f"{folder}/{filename}" if folder else filename
    return path, content


def _planned_writes(path: str, content: str) -> list[dict[str, Any]]:
    """Split large content into write_file + append_file chunks (≤4000 chars)."""
    if len(content) <= 6000:
        return [{"id": "det-write-1", "type": "function",
                 "function": {"name": "write_file", "arguments": {"path": path, "content": content}}}]
    calls = []
    chunks = [content[i:i + 4000] for i in range(0, len(content), 4000)]
    for idx, chunk in enumerate(chunks):
        name = "write_file" if idx == 0 else "append_file"
        calls.append({"id": f"det-{name}-{idx}", "type": "function",
                      "function": {"name": name, "arguments": {"path": path, "content": chunk}}})
    return calls


def _is_tool_parse_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "parse tool call" in text or "tool call arguments" in text


_THINK_KEYWORDS = re.compile(
    r"\b(debug|fix|error|bug|exception|algorithm|equation|integral|derivative|proof|theorem|"
    r"optimize|architecture|strategy|compare|contrast|analy[sz]e|step.by.step|calculate|"
    r"probability|statistics|implement)\b",
    re.I,
)


def should_think(text: str) -> bool:
    """Balanced-mode heuristic: reasoning tokens are the slowest part of a
    turn, so spend them only on prompts that plausibly benefit (long or
    analytical/code/math questions). Greetings and simple questions answer
    directly, which is both faster and usually more accurate here."""
    t = (text or "").strip()
    if len(t) >= 220:
        return True
    if _THINK_KEYWORDS.search(t):
        return True
    if len(t) >= 80 and re.search(r"\b(why|how does|how do|explain|difference between)\b", t, re.I):
        return True
    return len(t) >= 120 and "?" in t


_TRIVIAL_RE = re.compile(
    r"^(hi+|hello|hey|merhaba|selam|salam|bonjour|salut|hola|ciao|hallo|konnichiwa|annyeong|"
    r"xin chào|привет|здравствуйте|thanks|thank you|teşekkürler|merci|gracias|danke|ok|okay|bye|"
    r"good (?:morning|afternoon|evening)|günaydın|iyi akşamlar|nasılsın|how are you)[\s.!?]*$",
    re.I,
)


def _is_trivial_prompt(text: str) -> bool:
    t = (text or "").strip()
    return bool(t) and len(t) <= 60 and bool(_TRIVIAL_RE.match(t))


_CREATIVE_RE = re.compile(r"\b(haiku|poem|poetry|story|joke|song|lyrics|essay|novel|slogan|caption|tweet|limerick)\b", re.I)


def _search_skip_result(last_user: str) -> Optional[str]:
    if _is_trivial_prompt(last_user):
        return json.dumps({"error": "Search is not needed for a greeting or small talk. Answer directly in the user's language."})
    if _CREATIVE_RE.search(last_user or ""):
        return json.dumps({"error": "This is a creative writing request, not a fact lookup. Do not search; write the answer directly."})
    return None


def _skip_search_if_trivial(call: dict[str, Any], last_user: str) -> Optional[tuple[str, dict[str, Any]]]:
    """Block web_search for greetings/small talk (the model sometimes searches
    instead of just answering "merhaba" back)."""
    fn = dict((call or {}).get("function") or {})
    if str(fn.get("name", "")) != "web_search":
        return None
    skip = _search_skip_result(last_user)
    if not skip:
        return None
    return skip, _annotate_call(call, skip)


_LANGUAGE_NAMES = {
    "turkish": "Turkish", "türkçe": "Turkish", "turkce": "Turkish",
    "english": "English", "ingilizce": "English",
    "german": "German", "almanca": "German",
    "french": "French", "fransızca": "French", "fransizca": "French",
    "spanish": "Spanish", "ispanyolca": "Spanish",
    "russian": "Russian", "rusça": "Russian", "rusca": "Russian",
    "arabic": "Arabic", "arapça": "Arabic", "arapca": "Arabic",
    "japanese": "Japanese", "japonca": "Japanese",
    "chinese": "Chinese", "çince": "Chinese", "cince": "Chinese",
    "korean": "Korean", "korece": "Korean",
    "italian": "Italian", "italyanca": "Italian",
    "portuguese": "Portuguese", "portekizce": "Portuguese",
}
_LANGUAGE_PATTERNS = [
    re.compile(r"\b(?:speak|talk|respond|reply|write|answer)(?:\s+only)?\s+(?:in\s+)?([a-zçğıöşü]+)", re.I),
    re.compile(r"\b(türkçe|turkce|ingilizce|almanca|fransızca|fransizca|ispanyolca|rusça|rusca|arapça|arapca|japonca|çince|cince|korece|italyanca|portekizce)\s+(?:konuş|konus|yaz|cevap\s+ver)", re.I),
    re.compile(r"\bfrom\s+now\s+on[^.\n]{0,30}\b(turkish|english|german|french|spanish|russian|arabic|japanese|chinese|korean|italian|portuguese)\b", re.I),
    re.compile(r"\bbundan\s+sonra[^.\n]{0,30}\b(türkçe|turkce|ingilizce|almanca|fransızca|fransizca|ispanyolca|rusça|rusca|arapça|arapca|japonca|çince|cince|korece|italyanca|portekizce)\b", re.I),
]


def _conversation_language(messages: list[dict[str, Any]]) -> Optional[str]:
    """Explicit language the user asked for earlier in this conversation."""
    for m in reversed(messages or []):
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        text = _content_to_text(m.get("content"))
        for pat in _LANGUAGE_PATTERNS:
            hit = pat.search(text)
            if hit:
                lang = _LANGUAGE_NAMES.get(hit.group(1).strip().lower())
                if lang:
                    return lang
    return None


_GENERIC_FILLER_RE = re.compile(
    r"how can i (?:help|assist) you|how may i (?:help|assist)|i'?m here to (?:help|assist)|i am here to (?:help|assist)",
    re.I,
)


def _is_memory_echo(reply: str) -> bool:
    """Whole reply is just a memory tag like <name>Milad</name>."""
    return bool(re.fullmatch(r"\s*<(?:name|username|user)>\s*[^<]{1,60}\s*</(?:name|username|user)>\s*", reply or "", flags=re.S))


def _is_generic_filler(reply: str, last_user: str) -> bool:
    """A short generic deflection in place of a substantive answer."""
    text = (reply or "").strip()
    if not text or len(text) >= 220 or _is_trivial_prompt(last_user):
        return False
    return bool(_GENERIC_FILLER_RE.search(text))


def _cacheable_reply(reply: str) -> bool:
    """Reject replies that merely echo prompt scaffolding back at the user.

    A tiny model occasionally copies a system-prompt block verbatim. Caching
    that would replay the mistake on every identical prompt, so it is never
    stored and the next request gets a fresh generation.
    """
    text = (reply or "").strip()
    if len(text) < 2:
        return False
    if _is_generic_refusal(text):
        return False
    low = text.lower()
    return not any(marker in low for marker in _PROMPT_ECHO_MARKERS)


_IDENTITY_ASK = re.compile(
    r"\b(who are you|what are you|your name|introduce yourself|who r u|"
    r"who made you|who built you|what model are you|which model)\b",
    re.IGNORECASE,
)

# A sentence ends at . ! ? followed by whitespace + a capital/quote/paren, or at
# the end. This skips periods inside domains like "(datanito.com)".
_SENTENCE_END = re.compile(r"[.!?](?=\s+[A-Z\"'“”(\[]|\s*$)")
_IDENTITY_LEAD_START = re.compile(r"^\s*#{0,6}\s*(?:i'?m|i am|as|datanito-oss-1)\b", re.IGNORECASE)
_IDENTITY_LEAD_MARK = re.compile(
    r"datanito-oss-1|local ai (?:assistant|model)|ai (?:assistant|model) by datanito",
    re.IGNORECASE,
)


def _unwrap_structured_reply(text: str) -> str:
    """Turn a JSON-shaped reply {title, content} into a clean document.

    The model sometimes answers in raw JSON (especially after emitting a
    `<name>` tag) or gets truncated mid-JSON by the token limit. When the
    user did not ask for JSON, present the content as a normal document.
    """
    raw = (text or "").strip()
    # Strip wrapper tags the model sometimes emits around the whole answer
    # (e.g. "<code>Paris</code>", "<markdown>...</markdown>"), repeatedly.
    for _ in range(4):
        stripped = re.sub(r"^\s*<(?:code|answer|markdown)[^>]*>\s*", "", raw, flags=re.I)
        stripped = re.sub(r"\s*</(?:code|answer|markdown)>\s*$", "", stripped, flags=re.I)
        if stripped == raw:
            break
        raw = stripped
    if "<markdown>" in raw.lower():
        raw = re.sub(r"</?markdown[^>]*>", "", raw, flags=re.I).strip()
    if "<answer>" in raw:
        _am = re.search(r"<answer>(.*?)</answer>", raw, flags=re.S | re.I)
        if _am:
            raw = _am.group(1).strip()
        else:
            stripped = re.sub(r"^\s*<answer>\s*", "", raw, flags=re.I).strip()
            if stripped:
                raw = stripped
            # bare "<answer>" only: fall through so refusal detection sees it
    if "<tools>" in raw:
        cleaned = re.sub(r"<tools>.*?</tools>", "", raw, flags=re.S).strip()
        if cleaned:
            return cleaned
        return text
    if not raw.startswith("{"):
        if re.match(r"<(?:!DOCTYPE|html|head|body|h[1-6]|p|ul|ol|div|section|article|header|footer|main|blockquote)[\s>]", raw, re.I):
            converted = _html_to_markdown(raw)
            if converted:
                return converted
        return raw
    obj: Any = None
    try:
        obj = json.loads(raw)
    except (TypeError, ValueError):
        obj = None
    if isinstance(obj, dict):
        content = obj.get("content") or obj.get("text") or obj.get("body") or ""
        title = str(obj.get("title") or "").strip()
        if content:
            body = str(content).strip()
            if title and not body.lower().startswith("#"):
                body = f"# {title}\n\n{body}"
            return body
        return text
    if re.match(r"<(?:!DOCTYPE|html|head|body|h[1-6]|p|ul|ol|div|section|article|header|footer|main|blockquote)[\s>]", raw, re.I):
        converted = _html_to_markdown(raw)
        if converted:
            return converted
    m = re.search(r'"content"\s*:\s*"', raw)
    if m:
        frag = raw[m.end():]
        if frag.endswith('"'):
            frag = frag[:-1]
        try:
            body = frag.encode("utf-8", "ignore").decode("unicode_escape", "ignore")
        except Exception:
            body = frag.replace('\\"', '"').replace("\\n", "\n")
        body = body.strip()
        tm = re.search(r'"title"\s*:\s*"([^"]+)"', raw)
        if tm and not body.startswith("#"):
            body = f"# {tm.group(1).strip()}\n\n{body}"
        if body:
            return body
    return text


def _html_to_markdown(text: str) -> str:
    """Convert a chat reply written in raw HTML blocks to Markdown."""
    import html as _html

    s = text or ""
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", s, flags=re.S | re.I)
    s = re.sub(r"<!DOCTYPE[^>]*>", "", s, flags=re.I)
    s = re.sub(r"<head[^>]*>.*?</head>", "", s, flags=re.S | re.I)
    bm = re.search(r"<body[^>]*>(.*)</body>", s, flags=re.S | re.I)
    if bm:
        s = bm.group(1)
    def _inner(fragment: str) -> str:
        return _html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()
    s = re.sub(r"<a[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", lambda m: f"[{_inner(m.group(2))}]({m.group(1)})", s, flags=re.S | re.I)
    s = re.sub(r"<(strong|b)[^>]*>(.*?)</\1>", lambda m: "**" + _inner(m.group(2)) + "**", s, flags=re.S | re.I)
    s = re.sub(r"<(em|i)[^>]*>(.*?)</\1>", lambda m: "*" + _inner(m.group(2)) + "*", s, flags=re.S | re.I)
    s = re.sub(r"<h([1-6])[^>]*>(.*?)</h\1>", lambda m: "\n" + "#" * int(m.group(1)) + " " + _inner(m.group(2)) + "\n", s, flags=re.S | re.I)
    s = re.sub(r"<li[^>]*>(.*?)</li>", lambda m: "- " + _inner(m.group(1)) + "\n", s, flags=re.S | re.I)
    s = re.sub(r"<p[^>]*>(.*?)</p>", lambda m: _inner(m.group(1)) + "\n\n", s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</(?:div|section|article|header|footer|main|ul|ol|blockquote|table|tr)>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = _html.unescape(s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _dedupe_sentences(text: str) -> str:
    """Drop immediately repeated sentences (a common small-model loop)."""
    if not text:
        return text
    parts: list[str] = []
    pos = 0
    for m in _SENTENCE_END.finditer(text):
        parts.append(text[pos:m.end()])
        pos = m.end()
    if pos < len(text):
        parts.append(text[pos:])
    if len(parts) < 2:
        return text
    kept: list[str] = []
    last_norm = ""
    for part in parts:
        norm = re.sub(r"[^a-z0-9]+", " ", part.lower()).strip()
        if norm and norm == last_norm:
            continue
        kept.append(part)
        if norm:
            last_norm = norm
    return _break_phrase_loops("".join(kept).strip())


def _break_phrase_loops(text: str) -> str:
    """Truncate degenerate phrase repetition loops ('AI, AI, AI, AI ...')."""
    words = (text or "").split()
    if len(words) < 16:
        return text
    lowered = [w.strip(",.;:!?").lower() for w in words]
    for plen in (1, 2, 3, 4, 5, 6):
        i = 0
        while i + plen * 4 <= len(lowered):
            chunk = lowered[i:i + plen]
            reps = 1
            j = i + plen
            while j + plen <= len(lowered) and lowered[j:j + plen] == chunk:
                reps += 1
                j += plen
            if reps >= 4:
                return " ".join(words[:i + plen])
            i += 1
    return text


def strip_identity_preamble(reply: str, last_user: str = "") -> str:
    """Remove stock self-introduction sentences from normal answers.

    The 1.5B model often restates its identity before (or inside) an answer
    even though the system prompt says not to. When the user did not ask who
    the assistant is, drop up to two sentences that open in the first person
    and mention the model identity. Sentence boundaries follow
    ``_SENTENCE_END`` so periods inside "(datanito.com)" do not split a
    sentence. If everything would be dropped, the original text is kept.
    """
    text = reply or ""
    if not text:
        return text
    if _IDENTITY_ASK.search(last_user or ""):
        return _dedupe_sentences(text)
    # Drop a leading persona-title heading ("# Datanito-Persona-1") when the
    # sentence loop below will also drop the identity sentence that follows.
    _heading = re.match(r"^#+\s*Datanito[\w-]*\s*\n", text)
    if _heading:
        text = text[_heading.end():]
    sentences: list[str] = []
    pos = 0
    for m in _SENTENCE_END.finditer(text):
        sentences.append(text[pos:m.end()])
        pos = m.end()
    if pos < len(text):
        sentences.append(text[pos:])
    kept: list[str] = []
    dropped = 0
    for sentence in sentences:
        if dropped < 2 and _IDENTITY_LEAD_START.search(sentence) and (_IDENTITY_LEAD_MARK.search(sentence) or re.search(r"\bi am datanito\b", sentence, re.I)):
            dropped += 1
            continue
        kept.append(sentence)
    result = "".join(kept).strip()
    return _dedupe_sentences(result if result else text)


def _name_statement_ack(text: str, project_scope: Optional[str], memory_store: MemoryStore) -> Optional[str]:
    """Acknowledge a short pure-fact statement without generating text.

    Generating a reply to "my name is Milad" is how the model ended up
    volunteering its own identity. The server has already saved the facts,
    so answer deterministically when the message is only fact statements
    (no question, no task mixed in).
    """
    t = (text or "").strip()
    if not t or "?" in t or len(t.split()) > 20:
        return None
    if re.search(r"\b(summarize|summarise|write|create|build|explain|translate|fix|make|generate|draft|code)\b", t, re.I):
        return None
    clauses = [c for c in _CLAUSE_SPLIT_RE.split(t) if c and c.strip()]
    if not clauses or any(_extract_clause(c) is None for c in clauses):
        return None
    intents = extract_memory_intents(t)
    name_intent = next((i for i in intents if i["key"] == "name"), None)
    if not name_intent:
        return None
    name = memory_store.canonical_name(project_scope) or clean_name_value(name_intent["value"])
    return f"Nice to meet you, {name}." if name else None


def _sampling_extra(adapter: Any, frequency_penalty: float) -> Optional[dict[str, Any]]:
    """Penalise token loops without touching deterministic-ish code output much."""
    if getattr(adapter, "name", "") == "ollama":
        return None
    fp = max(0.0, min(2.0, float(frequency_penalty or 0.0)))
    return {"frequency_penalty": fp} if fp else None


def _fallback_without_thinking(adapter: BaseAdapter, model: str, wire: list[dict[str, Any]], *, temperature: float, top_p: float, max_tokens: int, response_format: Optional[dict[str, Any]], plan: RuntimePlan, chat_template_kwargs: Optional[dict[str, Any]], extra: Optional[dict[str, Any]] = None) -> str:
    """Second pass for models that put the whole answer in the reasoning block.

    Some small reasoning models never emit final content when thinking is on.
    Re-running with thinking disabled produces the user-visible answer instead
    of an empty bubble, at the cost of one extra local generation.
    """
    ctk = dict(chat_template_kwargs or {})
    ctk["enable_thinking"] = False
    message = adapter.chat_message(
        model, wire,
        temperature=temperature, top_p=top_p, max_tokens=max(256, max_tokens),
        response_format=response_format, plan=plan,
        enable_thinking=False, chat_template_kwargs=ctk, extra=extra,
    )
    content, tagged = split_thinking(message.get("content") or "")
    return content or tagged


def generate_reply(
    backend: str,
    model: str,
    messages: list[dict[str, Any]],
    plan: RuntimePlan,
    temperature: float = 0.4,
    top_p: float = 0.9,
    repeat_penalty: float = 1.08,
    frequency_penalty: float = 0.2,
    max_tokens: int = 1024,
    show_thinking: bool = True,
    endpoint: str = "",
    cache: Optional[PromptCache] = None,
    memory_store: Optional[MemoryStore] = None,
    skill_registry: Optional[SkillRegistry] = None,
    use_cache: bool = True,
    response_format: Optional[dict[str, Any]] = None,
    project_scope: Optional[str] = None,
    timeout: float = 120.0,
    tools: Optional[list[dict[str, Any]]] = None,
    tool_choice: Optional[Any] = None,
    enable_thinking: Optional[bool] = None,
    chat_template_kwargs: Optional[dict[str, Any]] = None,
    permission_callback: Optional[Any] = None,
    permission_mode: bool = False,
    api_key: str = "",
) -> InferenceResult:
    t0 = time.perf_counter()
    temperature = max(0.0, min(2.0, float(temperature)))
    top_p = max(0.05, min(1.0, float(top_p)))
    max_tokens = max(1, min(int(max_tokens or 1024), 8192))
    rf = validate_response_format(response_format)
    normalized = normalize_messages(messages)
    ctx = int(getattr(plan, "num_ctx", 8192) or 8192)
    normalized, context_trimmed = _fit_context(normalized, max(1024, max(4096, min(ctx, 16384)) - min(max_tokens, 2048) - 512))
    last_raw = next((str(m.get("content", "")) for m in reversed(normalized) if m.get("role") == "user"), "")
    if enable_thinking is None:
        enable_thinking = should_think(last_raw)
    has_images = any(m.get("images") for m in normalized)
    has_tool_traffic = bool(tools) or any(m.get("tool_calls") or m.get("tool_call_id") for m in normalized)
    composed, pii_total = _compose_system(normalized, memory_store, skill_registry, project_scope, any(is_builtin_call(t) for t in (tools or [])))

    # Explicit self-recall ("what is my name?") is answered from storage: a
    # 1.5B model fills that gap with an invented name, which is worse than a
    # one-line lookup.
    if memory_store and not has_images and rf is None and not has_tool_traffic:
        recalled = memory_store.recall_answer(_last_user_text(normalized), project_scope) or _name_statement_ack(_last_user_text(normalized), project_scope, memory_store)
        if recalled:
            elapsed = max(0.005, time.perf_counter() - t0)
            return InferenceResult(recalled, "", model, False, round(elapsed * 1000, 2), 0.0, 0, pii_total, 0.2, None, context_trimmed=context_trimmed)

    mem_d = memory_store.digest(project_scope, _last_user_text(normalized)) if memory_store else "none"
    sk_d = skill_registry.digest() if skill_registry else "none"
    think_tag = "auto" if enable_thinking is None else ("on" if enable_thinking else "off")
    cache_key = ""
    # Cache only plain factual text: tools, tool history, images, structured
    # output, or explicit reasoning-on runs must never share a cache entry.
    # Thinking mode is part of the key, so off/auto never contaminate each other.
    if cache and use_cache and temperature <= 0.7 and not has_images and rf is None and not has_tool_traffic and enable_thinking is not True:
        cache_key = cache.make_key(model, composed, temperature, mem_d, sk_d, think_tag)
        hit = cache.get(cache_key)
        if hit is not None and _cacheable_reply(hit.reply):
            return InferenceResult(hit.reply, hit.reasoning if show_thinking else "", model, True, max(0.2, round((time.perf_counter() - t0) * 1000, 2)), 999.0, hit.tokens_saved, pii_total, 0.2, None, context_trimmed=context_trimmed)

    adapter: BaseAdapter = get_adapter(backend, endpoint=endpoint, timeout=timeout, api_key=api_key)
    sampling = _sampling_extra(adapter, frequency_penalty)
    # Built-in Agent tools are executed here, server-side, for up to three
    # rounds; unknown (client) tools are returned untouched as before.
    work: list[dict[str, Any]] = list(composed)
    executed_calls: list[dict[str, Any]] = []
    _seen_tools: dict[str, tuple[str, dict[str, Any]]] = {}
    wire: list[dict[str, Any]] = []
    message: dict[str, Any] = {}
    _parse_retried = False
    for _round in range(7):
        wire = to_backend_messages(adapter.name, work)
        try:
            message = adapter.chat_message(model, wire, temperature=temperature, top_p=top_p, max_tokens=max_tokens, response_format=rf, plan=plan, tools=tools, tool_choice=tool_choice, enable_thinking=enable_thinking, chat_template_kwargs=chat_template_kwargs, extra=sampling)
        except BackendError as _exc:
            if _is_tool_parse_error(_exc) and not _parse_retried:
                # Truncated/huge tool-call JSON: retry once with a much larger
                # token budget and an instruction to split large writes.
                _parse_retried = True
                max_tokens = 8192
                work.append({"role": "system", "content": "Your previous tool call was truncated and could not be parsed. Keep each file write under about 250 lines: use write_file for the first part and append_file for the rest, then finish."})
                continue
            if _is_tool_parse_error(_exc):
                message = {"content": "", "tool_calls": []}
                break
            raise
        calls_now = list(message.get("tool_calls") or [])
        if not calls_now and message.get("content"):
            parsed_calls, cleaned_text = parse_text_tool_calls(str(message.get("content") or ""))
            if parsed_calls:
                calls_now = parsed_calls
                message = {**message, "content": cleaned_text}
        if not calls_now or _round == 6 or not all(is_builtin_call(c) for c in calls_now):
            break
        work.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls_now})
        for call in calls_now:
            skipped = _skip_search_if_trivial(call, last_raw)
            result, annotated = skipped if skipped else _run_tool_with_permission(call, permission_mode, permission_callback, _seen_tools)
            executed_calls.append(annotated)
            work.append({"role": "tool", "content": result, "tool_call_id": call.get("id", ""), "name": str((call.get("function") or {}).get("name", ""))})
    raw_text = message.get("content") or ""
    reply, tag_reasoning = split_thinking(raw_text)
    reasoning = message.get("reasoning_content") or tag_reasoning
    tool_calls = list(message.get("tool_calls") or [])
    if not reply.strip() and reasoning.strip() and not tool_calls and enable_thinking is not False:
        try:
            fb = _fallback_without_thinking(adapter, model, wire, temperature=temperature, top_p=top_p, max_tokens=max_tokens, response_format=rf, plan=plan, chat_template_kwargs=chat_template_kwargs, extra=sampling)
            if fb.strip():
                reply = fb
        except BackendError:
            pass
    reply = strip_identity_preamble(reply, last_raw)
    if "<tool_call>" in reply:
        reply = parse_text_tool_calls(reply)[1]
    # Honesty retry: a generic refusal, or a claim that files were created /
    # listed with no tool result behind it, gets one corrective pass with
    # thinking off. With tools offered the retry can actually call them; the
    # loop executes built-in calls exactly like the main path above.
    _claim_bad = ((_is_unverified_claim(reply) and not executed_calls)
                  or (_is_deferred_task(reply, last_raw) and not _successful_write(executed_calls))) and not tool_calls
    _filler_bad = _is_generic_filler(reply, last_raw) and not tool_calls
    _refusal_bad = _is_generic_refusal(reply) and not _IDENTITY_ASK.search(last_raw or "")
    if (_refusal_bad or _claim_bad or _filler_bad) and not tool_calls and rf is None:
        try:
            corrective_text = _CORRECTIVE_CLAIM_SYSTEM if _claim_bad else _CORRECTIVE_SYSTEM
            # Do not append the refused/claimed reply: a small model tends to
            # repeat its own last text when it stays in context.
            work2: list[dict[str, Any]] = list(work) + [
                {"role": "system", "content": corrective_text},
            ]
            ctk2 = dict(chat_template_kwargs or {})
            _retry_think = _is_memory_echo(reply)
            ctk2["enable_thinking"] = _retry_think
            for _r2 in range(3):
                msg2 = adapter.chat_message(
                    model, to_backend_messages(adapter.name, work2),
                    temperature=min(temperature, 0.5), top_p=top_p, max_tokens=max_tokens,
                    response_format=rf, plan=plan, tools=tools, tool_choice=tool_choice,
                    enable_thinking=_retry_think, chat_template_kwargs=ctk2, extra=sampling,
                )
                calls2 = list(msg2.get("tool_calls") or [])
                if not calls2 and msg2.get("content"):
                    calls2, cleaned2 = parse_text_tool_calls(str(msg2.get("content") or ""))
                    if calls2:
                        msg2 = {**msg2, "content": cleaned2}
                reply2, _tag2 = split_thinking(msg2.get("content") or "")
                reply2 = strip_identity_preamble(reply2, last_raw)
                if calls2 and all(is_builtin_call(c) for c in calls2) and _r2 < 2:
                    work2.append({"role": "assistant", "content": msg2.get("content") or "", "tool_calls": calls2})
                    for call in calls2:
                        skipped = _skip_search_if_trivial(call, last_raw)
                        result, annotated = skipped if skipped else _run_tool_with_permission(call, permission_mode, permission_callback, _seen_tools)
                        executed_calls.append(annotated)
                        work2.append({"role": "tool", "content": result, "tool_call_id": call.get("id", ""), "name": str((call.get("function") or {}).get("name", ""))})
                    continue
                if reply2.strip() and not _is_generic_refusal(reply2) and not (_is_unverified_claim(reply2) and not executed_calls):
                    reply = reply2
                    if msg2.get("reasoning_content"):
                        reasoning = msg2.get("reasoning_content") or reasoning
                break
        except BackendError:
            pass
    reply = _unwrap_structured_reply(reply)
    # Deterministic completion: the user asked for a file, no successful
    # write happened, but the reply contains the code to write. Do it for
    # real instead of leaving the user with narration only.
    if (tools and any(is_builtin_call(t) and str((t.get("function") or {}).get("name")) == "write_file" for t in tools)
            and _CREATE_INTENT_RE.search(last_raw or "") and not _successful_write(executed_calls) and rf is None):
        extracted = _extract_requested_file(last_raw, reply)
        if extracted:
            _path, _content = extracted
            _planned = _planned_writes(_path, _content)
            _first_ok = True
            for _idx, _call in enumerate(_planned):
                if _idx == 0:
                    _result, _annotated = _run_tool_with_permission(_call, permission_mode, permission_callback, _seen_tools)
                elif _first_ok:
                    _result, _annotated = _run_tool_with_permission(_call, False, None, _seen_tools)
                else:
                    _result = json.dumps({"error": "Skipped: the first write chunk failed or was denied.", "denied": True})
                    _annotated = _annotate_call(_call, _result)
                executed_calls.append(_annotated)
                _first_ok = bool(_annotated.get("_ok")) and _first_ok
            done_calls = [c for c in _planned]
            work.append({"role": "assistant", "content": "", "tool_calls": done_calls})
            for _call in done_calls:
                _ann = next((a for a in executed_calls if a.get("id") == _call.get("id")), None)
                _res_text = json.dumps(_ann.get("_result")) if _ann and _ann.get("_result") is not None else ""
                work.append({"role": "tool", "content": _res_text, "tool_call_id": _call["id"], "name": str((_call.get("function") or {}).get("name", ""))})
            if any(a.get("_ok") for a in executed_calls):
                try:
                    ctk4 = dict(chat_template_kwargs or {})
                    ctk4["enable_thinking"] = False
                    msg4 = adapter.chat_message(
                        model, to_backend_messages(adapter.name, work),
                        temperature=min(temperature, 0.5), top_p=top_p, max_tokens=max_tokens,
                        response_format=rf, plan=plan, tools=tools, tool_choice=tool_choice,
                        enable_thinking=False, chat_template_kwargs=ctk4, extra=sampling,
                    )
                    reply4, _tag4 = split_thinking(msg4.get("content") or "")
                    reply4 = strip_identity_preamble(reply4, last_raw)
                    if "<tool_call>" in reply4:
                        reply4 = parse_text_tool_calls(reply4)[1]
                    if reply4.strip() and not _is_generic_refusal(reply4) and not _is_unverified_claim(reply4):
                        reply = reply4
                except BackendError:
                    pass
    # Tools ran but the model stopped without answering: one summarizing pass.
    if not reply.strip() and executed_calls and not tool_calls and rf is None:
        try:
            work3 = list(work) + [{"role": "system", "content": "The tools above already ran successfully. Answer the user now: summarize what was done using the exact paths from the tool results. Do not claim anything beyond those results."}]
            ctk3 = dict(chat_template_kwargs or {})
            ctk3["enable_thinking"] = False
            msg3 = adapter.chat_message(
                model, to_backend_messages(adapter.name, work3),
                temperature=min(temperature, 0.5), top_p=top_p, max_tokens=max_tokens,
                response_format=rf, plan=plan, enable_thinking=False,
                chat_template_kwargs=ctk3, extra=sampling,
            )
            reply3, _tag3 = split_thinking(msg3.get("content") or "")
            reply3 = strip_identity_preamble(reply3, last_raw)
            if "<tool_call>" in reply3:
                reply3 = parse_text_tool_calls(reply3)[1]
            if reply3.strip():
                reply = reply3
        except BackendError:
            pass
    if not reply.strip() and executed_calls:
        done_bits = []
        for _c in executed_calls:
            _r = _c.get("_result") or {}
            _p = _r.get("path") or _r.get("to") or ""
            if _p:
                done_bits.append(f"`{_p}`")
        if done_bits:
            reply = "Done: " + ", ".join(done_bits) + "."
    finish_reason = "tool_calls" if tool_calls else "stop"
    tool_calls = executed_calls + tool_calls
    elapsed = max(0.005, time.perf_counter() - t0)
    est_tokens = _estimate_tokens(reply)
    # Throughput counts every generated token, including hidden reasoning, so
    # "on" mode does not report an artificially low tok/s figure.
    generated = est_tokens + (_estimate_tokens(reasoning) if reasoning.strip() else 0)
    json_valid: Optional[bool] = None
    if rf is not None and rf.get("type") in ("json_object", "json_schema"):
        try:
            parsed = json.loads(reply)
            if rf["type"] == "json_schema":
                errs = validate_json_schema(parsed, rf["json_schema"]["schema"])
                json_valid = not errs
            else:
                json_valid = True
        except json.JSONDecodeError:
            json_valid = False
    if cache and cache_key and _cacheable_reply(reply):
        cache.put(cache_key, model, last_raw, reply, reasoning, est_tokens)
    return InferenceResult(reply, reasoning if show_thinking else "", model, False, round(elapsed * 1000, 2), round(generated / elapsed, 1), 0, pii_total, round((elapsed * 1000) * 0.4, 2), json_valid, tool_calls, finish_reason, context_trimmed=context_trimmed)


def _stream_reply_once(
    backend: str,
    model: str,
    messages: list[dict[str, Any]],
    plan: RuntimePlan,
    temperature: float = 0.4,
    top_p: float = 0.9,
    repeat_penalty: float = 1.08,
    frequency_penalty: float = 0.2,
    max_tokens: int = 1024,
    show_thinking: bool = True,
    endpoint: str = "",
    cache: Optional[PromptCache] = None,
    memory_store: Optional[MemoryStore] = None,
    skill_registry: Optional[SkillRegistry] = None,
    use_cache: bool = True,
    response_format: Optional[dict[str, Any]] = None,
    project_scope: Optional[str] = None,
    timeout: float = 120.0,
    abort: Optional[Abortable] = None,
    tools: Optional[list[dict[str, Any]]] = None,
    tool_choice: Optional[Any] = None,
    enable_thinking: Optional[bool] = None,
    chat_template_kwargs: Optional[dict[str, Any]] = None,
    reasoning_cap_chars: int = 8000,
    api_key: str = "",
) -> Iterator[dict[str, Any]]:
    """Yield ``{'type':'delta','content':...}`` events then one ``{'type':'final', ...}``.

    ``abort`` may be any object with an ``is_set()`` method (threading.Event);
    when set, streaming stops cleanly.
    """
    t0 = time.perf_counter()
    temperature = max(0.0, min(2.0, float(temperature)))
    top_p = max(0.05, min(1.0, float(top_p)))
    max_tokens = max(1, min(int(max_tokens or 1024), 8192))
    rf = validate_response_format(response_format)
    normalized = normalize_messages(messages)
    ctx = int(getattr(plan, "num_ctx", 8192) or 8192)
    normalized, context_trimmed = _fit_context(normalized, max(1024, max(4096, min(ctx, 16384)) - min(max_tokens, 2048) - 512))
    last_raw = next((str(m.get("content", "")) for m in reversed(normalized) if m.get("role") == "user"), "")
    if enable_thinking is None:
        enable_thinking = should_think(last_raw)
    has_images = any(m.get("images") for m in normalized)
    has_tool_traffic = bool(tools) or any(m.get("tool_calls") or m.get("tool_call_id") for m in normalized)
    has_builtin_tools = any(is_builtin_call(t) for t in (tools or []))
    composed, pii_total = _compose_system(normalized, memory_store, skill_registry, project_scope, has_builtin_tools)

    if memory_store and not has_images and rf is None and not has_tool_traffic:
        recalled = memory_store.recall_answer(_last_user_text(normalized), project_scope) or _name_statement_ack(_last_user_text(normalized), project_scope, memory_store)
        if recalled:
            elapsed = max(0.005, time.perf_counter() - t0)
            yield {"type": "delta", "content": recalled}
            yield {"type": "final", "reply": recalled, "reasoning": "", "cached": False, "ttft_ms": 0.2, "latency_ms": round(elapsed * 1000, 2), "tokens_per_sec": 0.0, "tokens_saved": 0, "pii_redacted_count": pii_total, "json_valid": None, "tool_calls": [], "finish_reason": "stop", "context_trimmed": context_trimmed}
            return

    mem_d = memory_store.digest(project_scope, _last_user_text(normalized)) if memory_store else "none"
    sk_d = skill_registry.digest() if skill_registry else "none"
    think_tag = "auto" if enable_thinking is None else ("on" if enable_thinking else "off")
    cache_key = ""
    # Cache only plain factual text: tools, tool history, images, structured
    # output, or explicit reasoning-on runs must never share a cache entry.
    if cache and use_cache and temperature <= 0.7 and not has_images and rf is None and not has_tool_traffic and enable_thinking is not True:
        cache_key = cache.make_key(model, composed, temperature, mem_d, sk_d, think_tag)
        hit = cache.get(cache_key)
        if hit is not None and _cacheable_reply(hit.reply):
            reply = hit.reply
            yield {"type": "delta", "content": reply}
            yield {"type": "final", "reply": reply, "reasoning": hit.reasoning if show_thinking else "", "cached": True, "ttft_ms": 0.2, "latency_ms": max(0.2, round((time.perf_counter() - t0) * 1000, 2)), "tokens_per_sec": 999.0, "tokens_saved": hit.tokens_saved, "pii_redacted_count": pii_total, "json_valid": None, "tool_calls": [], "finish_reason": "stop", "context_trimmed": context_trimmed}
            return

    adapter = get_adapter(backend, endpoint=endpoint, timeout=timeout, api_key=api_key)
    wire = to_backend_messages(adapter.name, composed)
    parts: list[str] = []
    reasoning_parts: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    ttft: Optional[float] = None
    # Buffer the opening so a stock self-introduction can be dropped before the
    # first token reaches the UI. Once decided, deltas stream through directly.
    lead = ""
    lead_done = False
    # If the buffered opening is a generic refusal, hold the whole round back:
    # the stream wrapper retries once with a corrective prompt, so the user
    # never sees the brush-off. `refusal_suppressed` travels on the final event.
    refusal_suppressed = False
    claim_suppressed = False
    try:
        sampling = _sampling_extra(adapter, frequency_penalty)
        for event in adapter.stream_chat_events(model, wire, temperature=temperature, top_p=top_p, max_tokens=max_tokens, response_format=rf, plan=plan, tools=tools, tool_choice=tool_choice, enable_thinking=enable_thinking, chat_template_kwargs=chat_template_kwargs, extra=sampling):
            if abort is not None and abort.is_set():
                break
            if ttft is None:
                ttft = (time.perf_counter() - t0) * 1000
            if event.get("content"):
                chunk = event["content"]
                parts.append(chunk)
                if lead_done:
                    if not refusal_suppressed and not claim_suppressed:
                        yield {"type": "delta", "content": chunk}
                else:
                    lead += chunk
                    if len(lead) >= 240 or re.search(r"[.!?](?=\s+[A-Z\"'“”([\]])", lead):
                        emit = strip_identity_preamble(lead, last_raw)
                        if emit and _is_generic_refusal(emit) and not _IDENTITY_ASK.search(last_raw or ""):
                            refusal_suppressed = True
                        elif emit.lstrip().startswith("<tool"):
                            refusal_suppressed = True
                        elif _is_generic_filler(emit, last_raw):
                            refusal_suppressed = True
                        elif emit and _is_unverified_claim(emit):
                            claim_suppressed = True
                        elif emit:
                            yield {"type": "delta", "content": emit}
                        lead_done = True
                        lead = ""
            if event.get("reasoning"):
                reasoning_parts.append(event["reasoning"])
                yield {"type": "reasoning", "content": event["reasoning"]}
                # Reasoning budget: if the model rambles in its head with no
                # answer emerging, cut over to the direct-answer fallback
                # instead of burning the whole token budget thinking.
                if reasoning_cap_chars and sum(len(p) for p in reasoning_parts) > reasoning_cap_chars and not "".join(parts).strip():
                    break
            if event.get("tool_calls"):
                tool_calls.extend(event["tool_calls"])
                yield {"type": "tool_calls", "tool_calls": event["tool_calls"]}
        if not lead_done and lead:
            emit = strip_identity_preamble(lead, last_raw)
            if emit and _is_generic_refusal(emit):
                refusal_suppressed = True
            elif emit and _is_unverified_claim(emit):
                claim_suppressed = True
            elif emit:
                yield {"type": "delta", "content": emit}
            lead_done = True
            lead = ""
    except BackendError:
        if parts:
            raw = "".join(parts)
            reply, tag_reasoning = split_thinking(raw)
            reply = _unwrap_structured_reply(strip_identity_preamble(reply, last_raw))
            reasoning = "".join(reasoning_parts) or tag_reasoning
            elapsed = max(0.005, time.perf_counter() - t0)
            yield {"type": "final", "reply": reply, "reasoning": reasoning if show_thinking else "", "cached": False, "ttft_ms": round(ttft or elapsed, 2), "latency_ms": round(elapsed * 1000, 2), "tokens_per_sec": round(_estimate_tokens(reply) / elapsed, 1), "tokens_saved": 0, "pii_redacted_count": pii_total, "json_valid": None, "aborted": True, "tool_calls": tool_calls, "finish_reason": "tool_calls" if tool_calls else "stop", "context_trimmed": context_trimmed, "refusal_suppressed": refusal_suppressed, "claim_suppressed": claim_suppressed}
            return
        raise
    raw = "".join(parts)
    reply, tag_reasoning = split_thinking(raw)
    reply = _unwrap_structured_reply(strip_identity_preamble(reply, last_raw))
    reasoning = "".join(reasoning_parts) or tag_reasoning
    if not reply.strip() and reasoning.strip() and not tool_calls and enable_thinking is not False:
        ctk = dict(chat_template_kwargs or {})
        ctk["enable_thinking"] = False
        fb_parts: list[str] = []
        fb_lead = ""
        fb_done = False
        try:
            for ev in adapter.stream_chat_events(
                model, wire, temperature=temperature, top_p=top_p, max_tokens=max(256, max_tokens),
                response_format=rf, plan=plan, enable_thinking=False, chat_template_kwargs=ctk, extra=sampling,
            ):
                if abort is not None and abort.is_set():
                    break
                if ev.get("content"):
                    fb_parts.append(ev["content"])
                    if fb_done:
                        if not refusal_suppressed and not claim_suppressed:
                            yield {"type": "delta", "content": ev["content"]}
                    else:
                        fb_lead += ev["content"]
                        if len(fb_lead) >= 240 or re.search(r"[.!?](?=\s+[A-Z\"'“”([\]])", fb_lead):
                            emit = strip_identity_preamble(fb_lead, last_raw)
                            if emit and _is_generic_refusal(emit):
                                refusal_suppressed = True
                            elif emit:
                                yield {"type": "delta", "content": emit}
                            fb_done = True
                            fb_lead = ""
            if not fb_done and fb_lead:
                emit = strip_identity_preamble(fb_lead, last_raw)
                if emit and _is_generic_refusal(emit):
                    refusal_suppressed = True
                elif emit:
                    yield {"type": "delta", "content": emit}
            fb_reply, fb_tag = split_thinking("".join(fb_parts))
            fb_reply = _unwrap_structured_reply(strip_identity_preamble(fb_reply, last_raw))
            if fb_reply.strip():
                reply = fb_reply
        except BackendError:
            pass
    elapsed = max(0.005, time.perf_counter() - t0)
    est = _estimate_tokens(reply)
    generated = est + (_estimate_tokens(reasoning) if reasoning.strip() else 0)
    json_valid: Optional[bool] = None
    if rf is not None and rf.get("type") in ("json_object", "json_schema"):
        try:
            parsed = json.loads(reply)
            json_valid = not validate_json_schema(parsed, rf["json_schema"]["schema"]) if rf["type"] == "json_schema" else True
        except json.JSONDecodeError:
            json_valid = False
    if cache and cache_key and _cacheable_reply(reply):
        cache.put(cache_key, model, last_raw, reply, reasoning, est)
    yield {
        "type": "final",
        "reply": reply,
        "reasoning": reasoning if show_thinking else "",
        "cached": False,
        "ttft_ms": round(ttft if ttft is not None else elapsed * 1000, 2),
        "latency_ms": round(elapsed * 1000, 2),
        "tokens_per_sec": round(generated / elapsed, 1),
        "tokens_saved": 0,
        "pii_redacted_count": pii_total,
        "json_valid": json_valid,
        "aborted": bool(abort is not None and abort.is_set()),
        "tool_calls": tool_calls,
        "finish_reason": "tool_calls" if tool_calls else "stop",
        "context_trimmed": context_trimmed,
        "refusal_suppressed": refusal_suppressed,
        "claim_suppressed": claim_suppressed,
    }


def stream_reply(*args: Any, **kwargs: Any) -> Iterator[dict[str, Any]]:
    """Stream one reply, executing built-in Agent tools between rounds.

    Round events (deltas, reasoning, tool calls) stream through live so the
    UI stays incremental; only the round's ``final`` event is held back so a
    tool round can be followed by the model's answer instead of ending the
    turn. At most three tool rounds run.
    """
    messages = list(kwargs.get("messages") or (args[2] if len(args) > 2 else []))
    tools = kwargs.get("tools") or (args[19] if len(args) > 19 else None)
    has_builtin = any(is_builtin_call(t) for t in (tools or []))
    permission_mode = bool(kwargs.get("permission_mode") or (len(args) > 24 and args[24]))
    permission_callback = kwargs.get("permission_callback") or (args[23] if len(args) > 23 else None)
    work = list(messages)
    executed: list[dict[str, Any]] = []
    _seen_tools = {}
    final: Optional[dict[str, Any]] = None
    force_no_think = False
    force_think = False
    honesty_done = False
    fallback_done = False
    _parse_retried = False
    force_big_tokens = False
    for _round in range(7):
        call_kwargs = dict(kwargs)
        call_kwargs.pop("permission_callback", None)
        call_kwargs.pop("permission_mode", None)
        call_args = list(args[:23])  # _stream_reply_once has no permission params
        if len(call_args) > 2:
            call_args[2] = work
        else:
            call_kwargs["messages"] = work
        if force_no_think:
            call_kwargs["enable_thinking"] = False
            if len(call_args) > 21:
                call_args[21] = False
        if force_think:
            call_kwargs["enable_thinking"] = True
            if len(call_args) > 21:
                call_args[21] = True
        if force_big_tokens:
            call_kwargs["max_tokens"] = 8192
            if len(call_args) > 8:
                call_args[8] = 8192
        final = None
        try:
            for event in _stream_reply_once(*call_args, **call_kwargs):
                if event.get("type") == "final":
                    final = event
                else:
                    yield event
        except BackendError as _exc:
            if _is_tool_parse_error(_exc) and not _parse_retried:
                _parse_retried = True
                force_big_tokens = True
                work = list(work) + [{"role": "system", "content": "Your previous tool call was truncated and could not be parsed. Keep each file write under about 250 lines: use write_file for the first part and append_file for the rest, then finish."}]
                continue
            if _is_tool_parse_error(_exc):
                final = {"type": "final", "reply": "", "reasoning": "", "cached": False, "ttft_ms": 0.2,
                         "latency_ms": 0.2, "tokens_per_sec": 0.0, "tokens_saved": 0, "pii_redacted_count": 0,
                         "json_valid": None, "tool_calls": [], "finish_reason": "stop",
                         "refusal_suppressed": False, "claim_suppressed": False}
            else:
                raise
        if final is None:
            return
        # Raw `<tool_call>` markup in the reply text: parse and execute it
        # like a structured call instead of showing markup to the user.
        markup_calls, cleaned_reply = parse_text_tool_calls(final.get("reply") or "")
        if markup_calls and all(is_builtin_call(c) for c in markup_calls) and _round < 6 and not final.get("aborted"):
            work.append({"role": "assistant", "content": cleaned_reply, "tool_calls": markup_calls})
            annotated_markup = []
            for call in markup_calls:
                if permission_mode and permission_callback is not None and _needs_permission(call):
                    yield {"type": "permission_request", "call": call}
                skipped = _skip_search_if_trivial(call, _last_user_text(work))
                result, annotated = skipped if skipped else _run_tool_with_permission(call, permission_mode, permission_callback, _seen_tools)
                annotated_markup.append(annotated)
                work.append({"role": "tool", "content": result, "tool_call_id": call.get("id", ""), "name": str((call.get("function") or {}).get("name", ""))})
            executed.extend(annotated_markup)
            yield {"type": "tool_calls", "tool_calls": annotated_markup}
            continue
        # Honesty retry: the round's deltas were held back, so the user never
        # saw the refusal or the unverified file claim. Retry once, thinking
        # off, with a corrective system turn (calling the real tool when tools
        # are offered). If the retry also fails, surface its text honestly.
        if final.get("refusal_suppressed") or final.get("claim_suppressed"):
            reply_text = final.get("reply") or ""
            claim_bad = bool(final.get("claim_suppressed")) or _is_unverified_claim(reply_text) or _is_deferred_task(reply_text, _last_user_text(work))
            bad = (_is_generic_refusal(reply_text) and not _IDENTITY_ASK.search(_last_user_text(work) or "")) or claim_bad or _is_generic_filler(reply_text, _last_user_text(work))
            if bad and not final.get("aborted") and not honesty_done:
                honesty_done = True
                corrective = _CORRECTIVE_CLAIM_SYSTEM if claim_bad else _CORRECTIVE_SYSTEM
                work = list(work) + [
                    {"role": "system", "content": corrective},
                ]
                if _is_memory_echo(reply_text):
                    force_think = True
                else:
                    force_no_think = True
                continue
            if not bad:
                if reply_text:
                    yield {"type": "delta", "content": cleaned_reply if (markup_calls or "<tool_call>" in reply_text) else reply_text}
                break
            # Corrective retry exhausted: fall through to the deterministic
            # file-write fallback below before giving up on this reply.
        # Deterministic completion: user asked for a file, no successful
        # write yet, but the reply contains the code. Write it for real.
        if (has_builtin and not fallback_done and not _successful_write(executed)
                and not final.get("aborted") and _CREATE_INTENT_RE.search(_last_user_text(work) or "")):
            extracted = _extract_requested_file(_last_user_text(work), final.get("reply") or "")
            if extracted:
                fallback_done = True
                _path, _content = extracted
                _planned = _planned_writes(_path, _content)
                _annotated_all: list[dict[str, Any]] = []
                _first_ok = True
                for _idx, _call in enumerate(_planned):
                    if _idx == 0 and permission_mode and permission_callback is not None and _needs_permission(_call):
                        yield {"type": "permission_request", "call": _call}
                        _result, _annotated = _run_tool_with_permission(_call, permission_mode, permission_callback, _seen_tools)
                    elif _idx == 0:
                        _result, _annotated = _run_tool_with_permission(_call, permission_mode, permission_callback, _seen_tools)
                    elif _first_ok:
                        _result, _annotated = _run_tool_with_permission(_call, False, None, _seen_tools)
                    else:
                        _result = json.dumps({"error": "Skipped: the first write chunk failed or was denied.", "denied": True})
                        _annotated = _annotate_call(_call, _result)
                    _annotated_all.append(_annotated)
                    _first_ok = bool(_annotated.get("_ok")) and _first_ok
                executed.extend(_annotated_all)
                yield {"type": "tool_calls", "tool_calls": _annotated_all}
                work.append({"role": "assistant", "content": "", "tool_calls": _planned})
                for _call in _planned:
                    _ann = next((a for a in _annotated_all if a.get("id") == _call.get("id")), None)
                    _res_text = json.dumps(_ann.get("_result")) if _ann and _ann.get("_result") is not None else ""
                    work.append({"role": "tool", "content": _res_text, "tool_call_id": _call["id"], "name": str((_call.get("function") or {}).get("name", ""))})
                continue
        if (final.get("refusal_suppressed") or final.get("claim_suppressed")):
            _rt = final.get("reply") or ""
            if _is_generic_refusal(_rt) or _is_unverified_claim(_rt) or _is_deferred_task(_rt, _last_user_text(work)):
                if _rt:
                    yield {"type": "delta", "content": cleaned_reply if (markup_calls or "<tool_call>" in _rt) else _rt}
                break
        if not (final.get("reply") or "").strip() and executed and not honesty_done and not final.get("tool_calls") and not final.get("aborted"):
            honesty_done = True
            work = list(work) + [{"role": "system", "content": "The tools above already ran successfully. Answer the user now: summarize what was done using the exact paths from the tool results. Do not claim anything beyond those results."}]
            force_no_think = True
            continue
        calls = list(final.get("tool_calls") or [])
        if not has_builtin or not calls or _round == 6 or not all(is_builtin_call(c) for c in calls):
            break
        work.append({"role": "assistant", "content": final.get("reply") or "", "tool_calls": calls})
        annotated_calls: list[dict[str, Any]] = []
        for call in calls:
            if permission_mode and permission_callback is not None and _needs_permission(call):
                yield {"type": "permission_request", "call": call}
            skipped = _skip_search_if_trivial(call, _last_user_text(work))
            result, annotated = skipped if skipped else _run_tool_with_permission(call, permission_mode, permission_callback, _seen_tools)
            annotated_calls.append(annotated)
            work.append({"role": "tool", "content": result, "tool_call_id": call.get("id", ""), "name": str((call.get("function") or {}).get("name", ""))})
        executed.extend(annotated_calls)
        yield {"type": "tool_calls", "tool_calls": annotated_calls}
    if final is not None:
        if executed:
            final = {**final, "tool_calls": executed + list(final.get("tool_calls") or [])}
        yield final
