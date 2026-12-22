"""``llm-edge`` command-line interface.

Commands:

* ``llm-edge serve`` (alias ``up``) -- start the HTTP workstation + OpenAI API.
* ``llm-edge tui``                   -- curses terminal UI.
* ``llm-edge chat``                  -- single-turn chat (non-interactive).
* ``llm-edge doctor``                -- hardware, RAM plan, backend health, UI assets.
* ``llm-edge stack``                 -- Datanito Stack detection report.
* ``llm-edge models``                -- list recommended models for this hardware.
* ``llm-edge pull``                  -- download a model via Ollama.
* ``llm-edge bench``                 -- quick throughput benchmark.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Optional

from . import __version__
from .backends import BACKEND_NAMES, check_health
from .cache import PromptCache
from .memory import MemoryStore
from .profiler import build_runtime_plan, detect_hardware, recommend_models
from .runtime import generate_reply, stream_reply
from .skills import SkillRegistry, detect_datanito_stack
from .storage import ChatStore

DEFAULT_MODEL = "datanito-oss-1:1.5b-iq4_xs"
GOVERNOR_CHOICES = ["eco", "balanced", "performance"]


def _add_serve_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--host", default="127.0.0.1", help="Bind host (default 127.0.0.1; use 0.0.0.0 only behind a proxy with --api-key).")
    p.add_argument("--port", type=int, default=8787, help="Bind port (default 8787).")
    p.add_argument("--backend", choices=list(BACKEND_NAMES), default="demo", help="Backend adapter (default demo, offline).")
    p.add_argument("--model", default=DEFAULT_MODEL, help="Model name served by the backend.")
    p.add_argument("--mode", choices=GOVERNOR_CHOICES, default="balanced", help="RAM governor mode.")
    p.add_argument("--max-ram-gb", type=float, default=None, help="Cap the RAM budget in GB.")
    p.add_argument("--endpoint", default="", help="Override the backend base URL (e.g. http://127.0.0.1:11434).")
    p.add_argument("--api-key", default="", help="If set, /v1/* requires 'Authorization: Bearer <key>'.")
    p.add_argument("--backend-timeout", type=float, default=120.0, help="Per-request backend timeout in seconds.")
    p.add_argument("--data-dir", default="", help="Override the state directory (default ~/.llm-edge-runtime).")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="llm-edge", description=f"Datanito LLM Edge Runtime {__version__} -- local OpenAI-compatible gateway with RAM governor, prompt cache and memory.")
    p.add_argument("--version", action="version", version=f"llm-edge-runtime {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    # serve / up
    p_serve = sub.add_parser("serve", help="Start the HTTP workstation + /v1 API (alias: up).")
    _add_serve_args(p_serve)
    p_up = sub.add_parser("up", help="Alias of 'serve'.")
    _add_serve_args(p_up)

    # tui
    p_tui = sub.add_parser("tui", help="Curses terminal UI.")
    p_tui.add_argument("--backend", choices=list(BACKEND_NAMES), default="demo")
    p_tui.add_argument("--model", default=DEFAULT_MODEL)
    p_tui.add_argument("--mode", choices=GOVERNOR_CHOICES, default="balanced")
    p_tui.add_argument("--max-ram-gb", type=float, default=None)
    p_tui.add_argument("--endpoint", default="")
    p_tui.add_argument("--backend-timeout", type=float, default=120.0)

    # chat (single-turn)
    p_chat = sub.add_parser("chat", help="Single-turn chat (non-interactive).")
    p_chat.add_argument("prompt", nargs="?", help="Prompt text (omit to read from stdin).")
    p_chat.add_argument("--backend", choices=list(BACKEND_NAMES), default="demo")
    p_chat.add_argument("--model", default=DEFAULT_MODEL)
    p_chat.add_argument("--mode", choices=GOVERNOR_CHOICES, default="balanced")
    p_chat.add_argument("--max-ram-gb", type=float, default=None)
    p_chat.add_argument("--endpoint", default="")
    p_chat.add_argument("--temperature", type=float, default=0.4)
    p_chat.add_argument("--top-p", type=float, default=0.9)
    p_chat.add_argument("--max-tokens", type=int, default=1024)
    p_chat.add_argument("--no-thinking", action="store_true", help="Hide reasoning tokens.")
    p_chat.add_argument("--json", action="store_true", help="Force JSON object output.")
    p_chat.add_argument("--json-schema", help="Path to JSON Schema file for structured output.")
    p_chat.add_argument("--backend-timeout", type=float, default=120.0)
    p_chat.add_argument("--data-dir", default="")
    p_chat.add_argument("--stream", action="store_true", help="Stream tokens to stdout.")

    # doctor
    p_doc = sub.add_parser("doctor", help="Diagnostics: hardware, RAM plan, backend health, UI assets.")
    p_doc.add_argument("--mode", choices=GOVERNOR_CHOICES, default="balanced")
    p_doc.add_argument("--max-ram-gb", type=float, default=None)
    p_doc.add_argument("--backend", choices=list(BACKEND_NAMES), default="demo", help="Backend to health-check in detail.")
    p_doc.add_argument("--endpoint", default="", help="Override the selected backend's base URL.")
    p_doc.add_argument("--data-dir", default="")

    # stack
    sub.add_parser("stack", help="Print Datanito Stack detection as JSON.")

    # models
    p_models = sub.add_parser("models", help="List recommended models for this hardware.")
    p_models.add_argument("--mode", choices=GOVERNOR_CHOICES, default="balanced")
    p_models.add_argument("--max-ram-gb", type=float, default=None)

    # pull (Ollama)
    p_pull = sub.add_parser("pull", help="Download a model via Ollama.")
    p_pull.add_argument("model", help="Model name (e.g. llama3.2:3b, qwen2.5:7b).")
    p_pull.add_argument("--endpoint", default="", help="Ollama endpoint (default: OLLAMA_HOST or http://127.0.0.1:11434).")

    # bench
    p_bench = sub.add_parser("bench", help="Quick throughput benchmark.")
    p_bench.add_argument("--backend", choices=list(BACKEND_NAMES), default="demo")
    p_bench.add_argument("--model", default=DEFAULT_MODEL)
    p_bench.add_argument("--mode", choices=GOVERNOR_CHOICES, default="balanced")
    p_bench.add_argument("--max-ram-gb", type=float, default=None)
    p_bench.add_argument("--endpoint", default="")
    p_bench.add_argument("--prompt", default="Explain quantum computing in simple terms.", help="Prompt to benchmark.")
    p_bench.add_argument("--max-tokens", type=int, default=512)
    p_bench.add_argument("--runs", type=int, default=3, help="Number of runs (first is warmup).")
    p_bench.add_argument("--backend-timeout", type=float, default=120.0)

    return p


def _data_dir(override: str = "") -> str:
    dd = override or os.path.expanduser("~/.llm-edge-runtime")
    os.makedirs(dd, exist_ok=True)
    return dd


def _ui_assets_report() -> dict[str, object]:
    from .server import UI_DIR

    report: dict[str, object] = {"dir": str(UI_DIR), "files": {}}
    files = report["files"]
    assert isinstance(files, dict)
    for name in ("index.html", "styles.css", "app.js"):
        p = UI_DIR / name
        files[name] = {"present": p.is_file(), "bytes": p.stat().st_size if p.is_file() else 0}
    report["ok"] = all(f["present"] for f in files.values())  # type: ignore[union-attr]
    return report


def _doctor(args: argparse.Namespace) -> int:
    hw = detect_hardware()
    plan = build_runtime_plan(hw, mode=args.mode, max_ram_gb=args.max_ram_gb)
    backends = {name: check_health(name, endpoint=args.endpoint if name == args.backend else "", connect_timeout=1.0).to_dict() for name in BACKEND_NAMES}
    selected = backends[args.backend]
    report = {
        "version": __version__,
        "hardware": hw.to_dict(),
        "plan": plan.to_dict(),
        "models": [m.to_dict() for m in recommend_models(hw, plan)],
        "datanito_stack": detect_datanito_stack(),
        "backends": backends,
        "selected_backend": selected,
        "ui_assets": _ui_assets_report(),
        "data_dir": _data_dir(args.data_dir),
        "recommended_llama_server_command": (
            f"llama-server -m <model.gguf> --mmproj <model.mmproj> --jinja --reasoning-format deepseek "
            f"-c {plan.num_ctx} -ngl 999 -fa on -ctk {plan.kv_cache_type} -ctv {plan.kv_cache_type} "
            f"-b {plan.batch_size} --threads {plan.num_thread} --port 8080"
        ),
    }
    print(json.dumps(report, indent=2))
    if not selected["ok"] and args.backend != "demo":
        print(f"hint: backend '{args.backend}' is not reachable -- {selected['detail']}", file=sys.stderr)
    if not report["ui_assets"]["ok"]:  # type: ignore[index]
        print("hint: packaged UI assets are missing; reinstall with 'pip install -e .' or from a wheel.", file=sys.stderr)
    return 0


def _stack(_args: argparse.Namespace) -> int:
    print(json.dumps(detect_datanito_stack(), indent=2))
    return 0


def _models(args: argparse.Namespace) -> int:
    hw = detect_hardware()
    plan = build_runtime_plan(hw, mode=args.mode, max_ram_gb=args.max_ram_gb)
    for m in recommend_models(hw, plan):
        d = m.to_dict()
        print(f"{d['name']:30}  {d['size_gb']:>5.1f}GB  {d['quant']:>6}  {d['backend']}  {'✓' if d['fits'] else '✗'}")
    return 0


def _pull(args: argparse.Namespace) -> int:
    import subprocess
    env = os.environ.copy()
    if args.endpoint:
        env["OLLAMA_HOST"] = args.endpoint
    try:
        result = subprocess.run(["ollama", "pull", args.model], check=True, capture_output=True, text=True, env=env)
        print(result.stdout)
        return 0
    except FileNotFoundError:
        print("Error: 'ollama' not found in PATH. Install Ollama first.", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as e:
        print(e.stderr, file=sys.stderr)
        return e.returncode


def _chat(args: argparse.Namespace) -> int:
    prompt = args.prompt
    if prompt is None:
        prompt = sys.stdin.read().strip()
    if not prompt:
        print("Error: empty prompt", file=sys.stderr)
        return 1

    hw = detect_hardware()
    plan = build_runtime_plan(hw, mode=args.mode, max_ram_gb=args.max_ram_gb)
    _, cache, mem, skills = ChatStore(), PromptCache(), MemoryStore(), SkillRegistry()

    response_format = None
    if args.json:
        response_format = {"type": "json_object"}
    elif args.json_schema:
        import json as _json
        with open(args.json_schema) as f:
            schema = _json.load(f)
        response_format = {"type": "json_schema", "json_schema": {"name": "response", "schema": schema}}

    enable_thinking = not args.no_thinking

    try:
        if args.stream:
            reasoning_started = False
            reasoning_closed = False
            reply_written = False
            final: dict = {}
            for ev in stream_reply(
                args.backend, args.model, [{"role": "user", "content": prompt}], plan,
                temperature=args.temperature, top_p=args.top_p, max_tokens=args.max_tokens,
                show_thinking=enable_thinking, endpoint=args.endpoint, cache=cache,
                memory_store=mem, skill_registry=skills, use_cache=True,
                response_format=response_format, timeout=args.backend_timeout,
                enable_thinking=enable_thinking,
                chat_template_kwargs={"enable_thinking": enable_thinking},
            ):
                event_type = ev.get("type")
                if event_type == "reasoning":
                    if enable_thinking:
                        if not reasoning_started:
                            sys.stdout.write("<think>\n")
                            reasoning_started = True
                        sys.stdout.write(ev.get("content", ""))
                        sys.stdout.flush()
                elif event_type == "delta":
                    if reasoning_started and not reasoning_closed:
                        sys.stdout.write("\n</think>\n\n")
                        reasoning_closed = True
                    sys.stdout.write(ev.get("content", ""))
                    sys.stdout.flush()
                    reply_written = True
                elif event_type == "final":
                    final = ev
            if reasoning_started and not reasoning_closed:
                sys.stdout.write("\n</think>\n\n")
                reasoning_closed = True
            if not reply_written and final.get("reply"):
                sys.stdout.write(final["reply"])
                reply_written = True
            if reply_written or reasoning_started:
                sys.stdout.write("\n")
                sys.stdout.flush()
            tool_calls = final.get("tool_calls") or []
            if tool_calls:
                print("\n--- Tool calls ---", file=sys.stderr)
                for tc in tool_calls:
                    print(f"  {tc['function']['name']}: {tc['function']['arguments']}", file=sys.stderr)
            return 0

        res = generate_reply(
            args.backend, args.model, [{"role": "user", "content": prompt}], plan,
            temperature=args.temperature, top_p=args.top_p, max_tokens=args.max_tokens,
            show_thinking=enable_thinking, endpoint=args.endpoint, cache=cache,
            memory_store=mem, skill_registry=skills, use_cache=True,
            response_format=response_format, timeout=args.backend_timeout,
            enable_thinking=enable_thinking,
            chat_template_kwargs={"enable_thinking": enable_thinking},
        )
        out = res.reply
        if res.reasoning and enable_thinking:
            out = f"<think>\n{res.reasoning}\n</think>\n\n{out}"
        print(out)
        if res.tool_calls:
            print("\n--- Tool calls ---", file=sys.stderr)
            for tc in res.tool_calls:
                print(f"  {tc['function']['name']}: {tc['function']['arguments']}", file=sys.stderr)
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def _bench(args: argparse.Namespace) -> int:
    hw = detect_hardware()
    plan = build_runtime_plan(hw, mode=args.mode, max_ram_gb=args.max_ram_gb)
    _, cache, mem, skills = ChatStore(), PromptCache(), MemoryStore(), SkillRegistry()

    print(f"Benchmarking {args.model} on {args.backend} ({args.runs} runs, {args.max_tokens} max tokens)")
    print(f"Hardware: {hw.cpu_cores}c, {hw.total_ram_gb:.1f}GB RAM, {hw.accelerator}")
    print(f"Plan: {plan.mode}, {plan.ram_budget_gb:.1f}GB budget, kv={plan.kv_cache_type}")
    print()

    times = []
    tokens_list = []
    ttft_list = []

    for i in range(args.runs):
        is_warmup = i == 0
        label = "warmup" if is_warmup else f"run {i}"
        t0 = time.perf_counter()
        try:
            res = generate_reply(
                args.backend, args.model, [{"role": "user", "content": args.prompt}], plan,
                temperature=0.7, top_p=0.9, max_tokens=args.max_tokens,
                show_thinking=False, endpoint=args.endpoint, cache=cache if not is_warmup else None,
                memory_store=mem, skill_registry=skills, use_cache=not is_warmup,
                timeout=args.backend_timeout, enable_thinking=False,
                chat_template_kwargs={"enable_thinking": False},
            )
            elapsed = time.perf_counter() - t0
            tps = res.tokens_per_sec
            if not is_warmup:
                times.append(elapsed)
                tokens_list.append(tps)
                ttft_list.append(res.ttft_ms)
            print(f"  {label:6}: {elapsed:.2f}s  {tps:.1f} tok/s  ttft={res.ttft_ms:.0f}ms  cached={res.cached}")
        except Exception as e:
            print(f"  {label:6}: FAILED - {e}")
            return 1

    if times:
        avg_t = sum(times) / len(times)
        avg_tps = sum(tokens_list) / len(tokens_list)
        avg_ttft = sum(ttft_list) / len(ttft_list)
        print()
        print(f"Average (excl. warmup): {avg_t:.2f}s  {avg_tps:.1f} tok/s  ttft={avg_ttft:.0f}ms")
    return 0


def _serve(args: argparse.Namespace) -> int:
    dd = _data_dir(args.data_dir)
    db, sk_dir = os.path.join(dd, "edge.db"), os.path.join(dd, "skills")
    hw = detect_hardware()
    plan = build_runtime_plan(hw, mode=args.mode, max_ram_gb=args.max_ram_gb)
    store, cache, mem, skills = ChatStore(db), PromptCache(db), MemoryStore(db), SkillRegistry(sk_dir)

    from .server import create_server

    srv = create_server(
        args.host, args.port, args.backend, args.model, hw, plan, store,
        api_key=args.api_key, endpoint=args.endpoint, cache=cache, memory_store=mem,
        skill_registry=skills, backend_timeout=args.backend_timeout,
    )
    url = f"http://{args.host}:{args.port}"
    print(f"llm-edge-runtime {__version__}")
    print(f"  workstation : {url}/")
    print(f"  OpenAI API  : {url}/v1  (model={args.model}, backend={args.backend}, mode={plan.mode}, kv={plan.kv_cache_type})")
    if args.api_key:
        print("  auth        : Bearer token required on /v1/*")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        srv.server_close()
    return 0


def _tui(args: argparse.Namespace) -> int:
    dd = _data_dir(getattr(args, "data_dir", ""))
    db, sk_dir = os.path.join(dd, "edge.db"), os.path.join(dd, "skills")
    hw = detect_hardware()
    plan = build_runtime_plan(hw, mode=args.mode, max_ram_gb=args.max_ram_gb)
    store, cache, mem, skills = ChatStore(db), PromptCache(db), MemoryStore(db), SkillRegistry(sk_dir)

    from .tui import run_tui

    run_tui(hw, plan, args.backend, args.model, args.endpoint, store, cache, mem, skills, backend_timeout=getattr(args, "backend_timeout", 120.0))
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.cmd == "doctor":
        return _doctor(args)
    if args.cmd == "stack":
        return _stack(args)
    if args.cmd == "models":
        return _models(args)
    if args.cmd == "pull":
        return _pull(args)
    if args.cmd == "chat":
        return _chat(args)
    if args.cmd == "bench":
        return _bench(args)
    if args.cmd in ("serve", "up"):
        return _serve(args)
    if args.cmd == "tui":
        return _tui(args)

    return 1


if __name__ == "__main__":
    raise SystemExit(main())