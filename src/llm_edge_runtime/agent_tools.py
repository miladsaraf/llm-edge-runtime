"""Built-in, sandboxed file tools for Agent mode.

The model may inspect and organize files, but only inside one workspace root
(``LLM_EDGE_WORKSPACE`` or the user's home directory). Every path is resolved
and checked against that root, writes and reads are size-capped, and there is
deliberately no delete tool. ``organize_folder`` is a dry run unless the model
explicitly passes ``dry_run=false``.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

MAX_READ_CHARS = 20_000
MAX_WRITE_CHARS = 200_000
MAX_LIST = 200

_BLOCKED_PARTS = {".ssh", ".gnupg", ".aws", "keychains", ".config/opencode"}


def workspace_root() -> Path:
    raw = os.environ.get("LLM_EDGE_WORKSPACE", "").strip()
    return Path(raw).expanduser().resolve() if raw else Path.home().resolve()


def builtin_tool_schemas() -> list[dict[str, Any]]:
    def fn(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
        return {"type": "function", "function": {"name": name, "description": description,
                "parameters": {"type": "object", "properties": properties, "required": required, "additionalProperties": False}}}

    return [
        fn("list_files", "List files and folders in the workspace (relative path, empty = root).",
           {"path": {"type": "string"}}, []),
        fn("read_file", "Read a text file in the workspace.", {"path": {"type": "string"}}, ["path"]),
        fn("write_file", "Create or overwrite a text file in the workspace.",
           {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
        fn("append_file", "Append text to a file (creates it if missing). Use for building large files in chunks after write_file.",
           {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
        fn("create_directory", "Create a folder in the workspace.", {"path": {"type": "string"}}, ["path"]),
        fn("move_path", "Move or rename a file or folder inside the workspace.",
           {"source": {"type": "string"}, "destination": {"type": "string"}}, ["source", "destination"]),
        fn("web_search", "Search the web for current information. Use this when the answer needs fresh or external facts (news, releases, prices, people, docs) instead of general knowledge, and cite the sources you use.",
           {"query": {"type": "string"}, "max_results": {"type": "integer"}}, ["query"]),
        fn("fetch_webpage", "Fetch a web page by URL and return its text. Use to read a specific link the user gave or a search result.",
           {"url": {"type": "string"}}, ["url"]),
        fn("organize_folder", "Group a folder's files into subfolders by type (images, documents, audio, video, code, archives, other). Dry run by default; set dry_run=false to actually move files.",
           {"path": {"type": "string"}, "dry_run": {"type": "boolean"}}, ["path"]),
    ]


def is_builtin_call(call: dict[str, Any]) -> bool:
    fn = (call or {}).get("function") or {}
    return str(fn.get("name", "")) in {t["function"]["name"] for t in builtin_tool_schemas()}


_SYSTEM_TOPLEVEL = {"etc", "usr", "var", "bin", "sbin", "sys", "proc", "dev", "Library", "System", "private", "cores", "home"}


def _resolve(raw: str) -> Path:
    root = workspace_root()
    text = str(raw or "").strip()
    candidate = Path(text).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    if resolved != root and root not in resolved.parents:
        # Models often emit workspace-intended paths with a leading slash
        # ("/agent-test-ws2"). Re-anchor those inside the workspace instead
        # of failing; genuine system locations stay blocked.
        parts = resolved.parts[1:]  # drop the anchor '/'
        # "/workspace/x" and "/home/x" mean the workspace root itself.
        if parts and parts[0].lower() in {"workspace", "home", "root", "project"}:
            parts = parts[1:]
        if parts and parts[0] in _SYSTEM_TOPLEVEL:
            raise ValueError(f"Path '{raw}' is outside the workspace ({root}).")
        if ".." in parts:
            raise ValueError(f"Path '{raw}' is outside the workspace ({root}).")
        resolved = root.joinpath(*parts).resolve()
        if resolved != root and root not in resolved.parents:
            raise ValueError(f"Path '{raw}' is outside the workspace ({root}).")
    parts = {p.lower() for p in resolved.relative_to(root).parts} if resolved != root else set()
    if parts & {".ssh", ".gnupg", ".aws", "keychains"}:
        raise ValueError(f"Path '{raw}' is in a protected location.")
    return resolved


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(workspace_root())) or "."
    except ValueError:
        return str(path)


_FILE_SUFFIXES = {".html", ".htm", ".txt", ".md", ".js", ".ts", ".py", ".json", ".css", ".csv", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf", ".zip"}

_EXT_KIND = {
    **{e: "images" for e in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".heic", ".tiff", ".bmp")},
    **{e: "documents" for e in (".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt", ".xls", ".xlsx", ".csv", ".ppt", ".pptx")},
    **{e: "audio" for e in (".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a")},
    **{e: "video" for e in (".mp4", ".mov", ".mkv", ".avi", ".webm")},
    **{e: "code" for e in (".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".yaml", ".yml", ".sh")},
    **{e: "archives" for e in (".zip", ".tar", ".gz", ".rar", ".7z", ".dmg", ".pkg")},
}


def execute_tool(name: str, args: Any) -> str:
    """Run one built-in tool and return a JSON string result for the model."""
    if isinstance(args, str):
        try:
            args = json.loads(args or "{}")
        except json.JSONDecodeError:
            args = {}
    args = args if isinstance(args, dict) else {}
    try:
        if name == "web_search":
            from .skills import search_web
            res = search_web(str(args.get("query", "")), int(args.get("max_results", 5) or 5))
            if not res.get("ok"):
                return json.dumps({"error": res.get("error") or "Search failed."})
            return json.dumps({"results": res.get("results", []), "text": str(res.get("text", ""))[:3000]})
        if name == "fetch_webpage":
            from .skills import fetch_web_context
            res = fetch_web_context(str(args.get("url", "")))
            if not res.get("ok"):
                return json.dumps({"error": res.get("error") or "Fetch failed."})
            return json.dumps({"url": res.get("url"), "title": res.get("title", ""), "text": str(res.get("text", ""))[:4000]})
        if name == "list_files":
            target = _resolve(str(args.get("path", "")))
            if not target.is_dir():
                return json.dumps({"error": f"'{_rel(target)}' is not a folder."})
            entries = []
            for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:MAX_LIST]:
                entries.append({"name": child.name, "type": "folder" if child.is_dir() else "file",
                                "size": child.stat().st_size if child.is_file() else None})
            return json.dumps({"path": _rel(target), "entries": entries})
        if name == "read_file":
            target = _resolve(str(args.get("path", "")))
            if not target.is_file():
                return json.dumps({"error": f"'{_rel(target)}' is not a file."})
            text = target.read_text(encoding="utf-8", errors="replace")[:MAX_READ_CHARS]
            return json.dumps({"path": _rel(target), "content": text})
        if name == "write_file":
            target = _resolve(str(args.get("path", "")))
            if target.exists() and target.is_dir():
                return json.dumps({"error": f"'{_rel(target)}' is a folder, not a file. Pick a file path inside it."})
            content = str(args.get("content", args.get("text", "")))
            if len(content) > MAX_WRITE_CHARS:
                return json.dumps({"error": "Content is too large to write."})
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return json.dumps({"path": _rel(target), "written_bytes": len(content.encode("utf-8"))})
        if name == "append_file":
            target = _resolve(str(args.get("path", "")))
            if target.exists() and target.is_dir():
                return json.dumps({"error": f"'{_rel(target)}' is a folder, not a file."})
            content = str(args.get("content", args.get("text", "")))
            if len(content) > MAX_WRITE_CHARS:
                return json.dumps({"error": "Content is too large to append."})
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8") as fh:
                fh.write(content)
            return json.dumps({"path": _rel(target), "appended_bytes": len(content.encode("utf-8"))})
        if name == "create_directory":
            target = _resolve(str(args.get("path", "")))
            if target.suffix.lower() in _FILE_SUFFIXES:
                return json.dumps({"error": f"'{_rel(target)}' looks like a file (extension {target.suffix}). Use write_file to create it instead of create_directory."})
            target.mkdir(parents=True, exist_ok=True)
            return json.dumps({"path": _rel(target), "created": True})
        if name == "move_path":
            source = _resolve(str(args.get("source", "")))
            dest = _resolve(str(args.get("destination", "")))
            if not source.exists():
                return json.dumps({"error": f"'{_rel(source)}' does not exist."})
            if dest.exists():
                return json.dumps({"error": f"'{_rel(dest)}' already exists."})
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(dest))
            return json.dumps({"from": _rel(source), "to": _rel(dest), "moved": True})
        if name == "organize_folder":
            target = _resolve(str(args.get("path", "")))
            dry_run = args.get("dry_run", True) is not False
            if not target.is_dir():
                return json.dumps({"error": f"'{_rel(target)}' is not a folder."})
            plan: list[dict[str, str]] = []
            for child in sorted(target.iterdir(), key=lambda p: p.name.lower()):
                if not child.is_file():
                    continue
                kind = _EXT_KIND.get(child.suffix.lower(), "other")
                dest = target / kind / child.name
                if dest == child:
                    continue
                plan.append({"from": _rel(child), "to": _rel(dest)})
                if not dry_run:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if not dest.exists():
                        shutil.move(str(child), str(dest))
            return json.dumps({"path": _rel(target), "dry_run": dry_run, "moves": plan})
        return json.dumps({"error": f"Unknown tool '{name}'."})
    except ValueError as exc:
        return json.dumps({"error": str(exc)})
    except OSError as exc:
        return json.dumps({"error": f"{type(exc).__name__}: {exc}"})

_TOOL_MARKUP_RE = re.compile(
    r"<tool_call>\s*<function=([A-Za-z0-9_.-]+)>(.*?)</function>\s*</tool_call>", re.S
)
_TOOL_PARAM_RE = re.compile(r"<parameter(?:=([A-Za-z0-9_.-]+))?>\s*(.*?)\s*</parameter>", re.S)
_PARAM_ALIASES = {"text": "content", "data": "content", "file": "path", "filename": "path",
                  "filepath": "path", "directory": "path", "folder": "path", "dir": "path"}


def parse_text_tool_calls(text: str) -> tuple[list[dict[str, Any]], str]:
    """Parse Hermes-style `<tool_call>` markup some models emit as plain text.

    Returns (calls, cleaned_text) with the markup removed from the text.
    Parameter names are normalized (`text` -> `content` for write_file) and
    JSON-looking values are decoded.
    """
    if not text or "<tool_call>" not in text:
        return [], text or ""
    calls: list[dict[str, Any]] = []
    for idx, m in enumerate(_TOOL_MARKUP_RE.finditer(text)):
        name = m.group(1).strip()
        args: dict[str, Any] = {}
        for pm in _TOOL_PARAM_RE.finditer(m.group(2)):
            key = (pm.group(1) or "").strip()
            raw = pm.group(2).strip()
            if not key:
                # Variant: <parameter>Content: hello agent</parameter>
                kv = re.match(r"([A-Za-z][\w-]*)\s*:\s*(.*)", raw, re.S)
                if kv:
                    key, raw = kv.group(1).strip().lower(), kv.group(2).strip()
                else:
                    continue
            try:
                val = json.loads(raw)
            except (TypeError, ValueError):
                val = raw
            key = _PARAM_ALIASES.get(key.lower(), key)
            args[key] = val
        calls.append({"id": f"parsed-{idx}", "type": "function",
                      "function": {"name": name, "arguments": args}})
    cleaned = _TOOL_MARKUP_RE.sub("", text)
    # Strip other markup fragments some models emit (e.g. <tool_call><function>run_code</function>)
    cleaned = re.sub(r"<function[^>]*>.*?</function>", "", cleaned, flags=re.S)
    cleaned = re.sub(r"</?tool_call[^>]*>", "", cleaned)
    return calls, cleaned.strip()
