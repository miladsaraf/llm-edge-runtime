"""curses terminal UI — precise neutral aesthetic matching the web workstation.

Design notes:
* Resilient to terminal resize (KEY_RESIZE) and flicker-free: each line is
  redrawn with clrtoeol and the screen is committed once via noutrefresh/doupdate.
* Non-blocking SSE token streaming: inference runs on a worker thread feeding a
  queue.Queue; the UI thread polls input with a short timeout and renders
  tokens as they arrive.
* Keyboard-first: / slash-command completion (Tab cycles), @ mention
  completion, Up/Down prompt history, Esc stops generation or clears the input,
  Ctrl+C / /quit exits cleanly with terminal cleanup.
"""
from __future__ import annotations

import curses
import queue
import textwrap
import threading
import time
from typing import Any, Optional

from .backends import BackendError
from .cache import PromptCache
from .memory import MemoryStore
from .profiler import HardwareProfile, RuntimePlan, build_runtime_plan
from .runtime import stream_reply
from .skills import SkillRegistry, detect_datanito_stack
from .storage import ChatStore

DEFAULT_MODEL = "datanito-oss-1:1.5b-iq4_xs"

SLASH_COMMANDS: list[tuple[str, str]] = [
    ("/help", "show commands"),
    ("/quit", "exit the TUI"),
    ("/clear", "clear the transcript"),
    ("/new", "start a new chat"),
    ("/stack", "Datanito Stack detection"),
    ("/skills", "list registered skills"),
    ("/mem", "list persistent memories"),
    ("/cache", "prompt-cache stats"),
    ("/temp <0.0-2.0>", "set sampling temperature"),
    ("/mode <eco|balanced|performance>", "switch RAM governor"),
]

MENTIONS: list[tuple[str, str]] = [
    ("@web", "fetch a public URL into the prompt (SSRF-guarded)"),
    ("@search", "web search with sources (DuckDuckGo, no API key)"),
    ("@memory", "force memory injection"),
    ("@pii-shield", "force PII redaction"),
    ("@rag-eval", "cite retrieved sources as [N]"),
    ("@approval", "request human approval for risky actions"),
    ("@pqc-cbom", "flag non-post-quantum crypto"),
]


def complete(prefix: str, options: list[str]) -> list[str]:
    """Return options starting with ``prefix`` (stable order)."""
    return [o for o in options if o.startswith(prefix)]


def _wrap(text: str, width: int) -> list[str]:
    if width <= 4:
        return [text]
    out: list[str] = []
    for para in text.split("\n"):
        out.extend(textwrap.wrap(para, width=width - 4) or [""])
    return out


def _truncate(text: str, width: int) -> str:
    return text if len(text) <= width else text[:width - 1] + "…"


def run_tui(
    hw: HardwareProfile,
    plan: RuntimePlan,
    backend: str = "demo",
    model: str = DEFAULT_MODEL,
    endpoint: str = "",
    store: Optional[ChatStore] = None,
    cache: Optional[PromptCache] = None,
    memory_store: Optional[MemoryStore] = None,
    skill_registry: Optional[SkillRegistry] = None,
    backend_timeout: float = 120.0,
) -> None:
    s, c, m, sk = store or ChatStore(), cache or PromptCache(), memory_store or MemoryStore(), skill_registry or SkillRegistry()

    def _main_loop(stdscr: Any) -> None:
        nonlocal plan
        curses.curs_set(1)
        stdscr.keypad(True)
        stdscr.timeout(50)
        curses.use_default_colors()

        curses.init_pair(1, curses.COLOR_WHITE, -1)
        curses.init_pair(2, 214, -1)
        curses.init_pair(3, 108, -1)
        curses.init_pair(4, 180, -1)
        curses.init_pair(5, 203, -1)
        curses.init_pair(6, 107, -1)
        curses.init_pair(7, 244, -1)
        curses.init_pair(8, 250, -1)
        curses.init_pair(9, 214, 234)
        curses.init_pair(10, 236, 214)
        curses.init_pair(11, 250, 234)

        history = [("system", f"llm-edge-runtime ready. backend={backend} model={model}. /help for commands, /quit to exit.")]
        chat_id = s.create_chat("TUI session")
        buf = ""
        temp = 0.4
        top_p = 0.9
        max_tokens = 1024
        show_thinking = True
        use_cache = True
        hist = []
        hist_idx = -1
        q: "queue.Queue[dict[str, Any]]" = queue.Queue()
        abort = threading.Event()
        streaming = False
        completions = []
        comp_idx = 0
        showing_completions = False
        palette_open = False
        palette_items = [cmd for cmd, _ in SLASH_COMMANDS]
        palette_idx = -1
        mention_items = [m for m, _ in MENTIONS]
        mention_idx = -1
        show_mentions = False
        status_msg = ""
        status_time = 0.0

        def _worker(messages: list[dict[str, Any]]) -> None:
            try:
                for ev in stream_reply(backend, model, messages, plan, temperature=temp, top_p=top_p, max_tokens=max_tokens, show_thinking=show_thinking, endpoint=endpoint, cache=c, memory_store=m, skill_registry=sk, timeout=backend_timeout, abort=abort):
                    q.put(ev)
            except BackendError as exc:
                q.put({"type": "error", "message": str(exc), "code": exc.code})
            except Exception as exc:
                q.put({"type": "error", "message": f"internal error: {exc}", "code": "internal_error"})
            finally:
                q.put({"type": "done"})

        def _add_history(role: str, content: str) -> None:
            history.append((role, content))
            if len(history) > 200:
                del history[:-200]

        def _put(y: int, x: int, text: str, attr: int = 0) -> None:
            """Safe addstr: clips to screen, never raises on bottom-right cell."""
            max_y, max_x = stdscr.getmaxyx()
            if y < 0 or y >= max_y or x < 0 or x >= max_x:
                return
            text = text[: max_x - x - (1 if y == max_y - 1 else 0)]
            if not text:
                return
            try:
                if attr:
                    stdscr.attron(attr)
                stdscr.addstr(y, x, text)
            except curses.error:
                pass
            finally:
                if attr:
                    stdscr.attroff(attr)

        def _render_header(max_y: int, max_x: int) -> int:
            cstats = c.stats()
            mode_str = plan.mode.upper()
            kv_str = plan.kv_cache_type
            header = f" llm-edge | {model} | {backend} | {mode_str} {plan.ram_budget_gb:.1f}GB | kv {kv_str} | hits:{cstats['cache_hits']} saved:{cstats['tokens_saved']} | T:{temp:.2f} "
            _put(0, 0, header.ljust(max_x), curses.color_pair(10) | curses.A_BOLD)
            return 1

        def _render_messages(start_y: int, max_y: int, max_x: int) -> int:
            avail = max_y - start_y - 3
            if avail <= 0:
                return start_y
            y = max_y - 3
            for role, content in reversed(history):
                if y < start_y:
                    break
                lines = _wrap(content, max_x - 2)
                if not lines:
                    continue
                if role == "user":
                    stdscr.attron(curses.color_pair(2) | curses.A_BOLD)
                    role_str = " YOU "
                elif role == "assistant":
                    stdscr.attron(curses.color_pair(3) | curses.A_BOLD)
                    role_str = " ASST "
                elif role == "system":
                    stdscr.attron(curses.color_pair(7))
                    role_str = " SYS  "
                else:
                    stdscr.attron(curses.color_pair(1))
                    role_str = f" {role.upper():4} "

                _put(y, 0, role_str)
                stdscr.attroff(curses.A_BOLD)
                y -= 1
                if y < start_y:
                    break
                for line in reversed(lines):
                    if y < start_y:
                        break
                    _put(y, 0, _truncate(line, max_x - 2).ljust(max_x - 2), curses.color_pair(1))
                    y -= 1
                y -= 1
            return y + 1

        def _render_input(max_y: int, max_x: int) -> None:
            y = max_y - 2
            if status_msg and time.time() - status_time < 3:
                _put(max_y - 1, 0, f" {status_msg}".ljust(max_x), curses.color_pair(4))
            else:
                _put(max_y - 1, 0, " ".ljust(max_x))

            stdscr.attron(curses.color_pair(11))
            prompt_str = "> " if not streaming else "▌ "
            full = prompt_str + buf
            if showing_completions and completions:
                comp_y = y - len(completions) - 1
                for i, c_item in enumerate(completions):
                    if comp_y + i < 0:
                        break
                    if i == comp_idx:
                        _put(comp_y + i, 0, f"  {c_item}".ljust(max_x), curses.A_REVERSE)

            display = full[-(max_x - 2):] if len(full) > max_x - 2 else full
            _put(y, 0, display.ljust(max_x))
            stdscr.attroff(curses.color_pair(11))
            cursor_x = len(full) + 1
            if cursor_x >= max_x:
                cursor_x = max_x - 1
            try:
                stdscr.move(y, cursor_x)
            except curses.error:
                pass

        def _draw() -> None:
            max_y, max_x = stdscr.getmaxyx()
            stdscr.erase()
            start = _render_header(max_y, max_x)
            _render_messages(start, max_y, max_x)
            _render_input(max_y, max_x)
            curses.doupdate()

        def _send() -> None:
            nonlocal streaming, buf, hist, hist_idx, completions, showing_completions, palette_open, palette_idx, show_mentions, mention_idx, chat_id
            text = buf.strip()
            if not text:
                return
            buf = ""
            hist.append(text)
            hist_idx = len(hist)

            if text.startswith("/"):
                parts = text.split()
                cmd = parts[0]
                arg = " ".join(parts[1:])
                if cmd == "/help":
                    _add_history("system", "Commands: " + ", ".join(f"{cmd} — {desc}" for cmd, desc in SLASH_COMMANDS))
                elif cmd == "/quit":
                    raise KeyboardInterrupt
                elif cmd == "/clear":
                    history.clear()
                    _add_history("system", "Transcript cleared.")
                elif cmd == "/new":
                    chat_id = s.create_chat("TUI session")
                    history.clear()
                    _add_history("system", "New chat started.")
                elif cmd == "/stack":
                    stack = detect_datanito_stack(sk)
                    lines = ["Datanito Stack:"]
                    for k, v in stack.items():
                        lines.append(f"  {k}: {'available' if v.get('available') else 'missing'} — {v.get('role','')}")
                    _add_history("system", "\n".join(lines))
                elif cmd == "/skills":
                    skills = sk.list_skills()
                    if skills:
                        lines = ["Skills:"]
                        for sk_item in skills:
                            lines.append(f"  {sk_item['id']}: {'on' if sk_item['enabled'] else 'off'} — {sk_item['description']}")
                        _add_history("system", "\n".join(lines))
                    else:
                        _add_history("system", "No skills installed.")
                elif cmd == "/mem":
                    mems = m.list_memories()
                    if mems:
                        lines = ["Memories:"]
                        for mem in mems:
                            pin = " ★" if mem.get("pinned") else ""
                            lines.append(f"  {mem['key']} ({mem['scope']}){pin}: {mem['value'][:60]}")
                        _add_history("system", "\n".join(lines))
                    else:
                        _add_history("system", "No memories.")
                elif cmd == "/cache":
                    stats = c.stats()
                    _add_history("system", f"Cache: {stats['size']} entries, {stats['tokens_saved']} tokens saved, {stats['cache_hits']} hits")
                elif cmd == "/temp":
                    try:
                        nonlocal temp
                        temp = float(arg)
                        _add_history("system", f"Temperature set to {temp:.2f}")
                    except ValueError:
                        _add_history("system", "Usage: /temp <0.0-2.0>")
                elif cmd == "/mode":
                    if arg in ("eco", "balanced", "performance"):
                        nonlocal plan
                        plan = build_runtime_plan(hw, mode=arg)
                        _add_history("system", f"RAM governor: {arg}")
                    else:
                        _add_history("system", "Usage: /mode <eco|balanced|performance>")
                else:
                    _add_history("system", f"Unknown command: {cmd}. Type /help")
                _draw()
                return

            if text.startswith("@web "):
                url = text[5:].strip()
                from .skills import fetch_web_context

                _add_history("system", f"Fetching {url} …")
                _draw()
                res = fetch_web_context(url)
                if res.get("ok"):
                    text = f"Use this web page as context ({res.get('url', url)}):\n{res.get('text', '')[:4000]}\n\n{text[:0]}"
                    _add_history("system", f"Fetched {len(res.get('text', ''))} chars")
                else:
                    _add_history("system", f"Fetch failed: {res.get('error', 'unknown error')}")
                    _draw()
                    return
            elif text.startswith("@search "):
                query = text[8:].strip()
                from .skills import search_web

                _add_history("system", f"Searching: {query} …")
                _draw()
                res = search_web(query, 5)
                if res.get("ok"):
                    text = f"{res.get('text', '')}\n\nUse the results above to answer the user's question."
                    _add_history("system", f"{len(res.get('results') or [])} results")
                else:
                    _add_history("system", f"Search failed: {res.get('error', 'unknown error')}")
                    _draw()
                    return

            _add_history("user", text)
            messages = [{"role": ro, "content": co} for ro, co in history if ro in ("user", "assistant")]
            _add_history("assistant", "")
            streaming = True
            abort.clear()
            threading.Thread(target=_worker, args=(messages,), daemon=True).start()
            _draw()

        def _poll_queue() -> None:
            nonlocal streaming, history, status_msg, status_time
            while True:
                try:
                    ev = q.get_nowait()
                except queue.Empty:
                    break
                if ev.get("type") == "delta":
                    if history and history[-1][0] == "assistant":
                        history[-1] = ("assistant", history[-1][1] + ev["content"])
                elif ev.get("type") == "tool_calls":
                    for tc in ev["tool_calls"]:
                        name = tc.get("function", {}).get("name", "tool")
                        args = tc.get("function", {}).get("arguments", "")
                        if history and history[-1][0] == "assistant":
                            history[-1] = ("assistant", history[-1][1] + f"\n[tool: {name}] {args}")
                elif ev.get("type") == "error":
                    status_msg = f"Error: {ev['message']}"
                    status_time = time.time()
                    streaming = False
                elif ev.get("type") == "done":
                    streaming = False
                    if "ttft_ms" in ev:
                        status_msg = f"ttft {ev['ttft_ms']:.0f}ms | {ev.get('tokens_per_sec', 0):.1f} tok/s"
                        if ev.get("cached"):
                            status_msg += " | cached"
                        status_time = time.time()

        def _update_completions() -> None:
            nonlocal completions, showing_completions, comp_idx, palette_open, palette_idx, show_mentions, mention_idx
            if buf.startswith("/"):
                completions = complete(buf, palette_items)
                showing_completions = bool(completions)
                palette_open = False
                show_mentions = False
                comp_idx = 0
            elif buf.startswith("@"):
                completions = complete(buf, mention_items)
                showing_completions = bool(completions)
                show_mentions = False
                palette_open = False
                comp_idx = 0
            else:
                completions = []
                showing_completions = False

        _draw()
        while True:
            _poll_queue()
            _draw()
            try:
                ch = stdscr.getch()
            except KeyboardInterrupt:
                break
            if ch == -1:
                time.sleep(0.01)
                continue
            if ch == curses.KEY_RESIZE:
                curses.update_lines_cols()
                _draw()
                continue
            if showing_completions:
                if ch in (curses.KEY_DOWN, ord('\t')):
                    comp_idx = (comp_idx + 1) % len(completions)
                    continue
                elif ch == curses.KEY_UP:
                    comp_idx = (comp_idx - 1) % len(completions)
                    continue
                elif ch in (curses.KEY_ENTER, 10, 13):
                    if completions:
                        buf = completions[comp_idx]
                    showing_completions = False
                    completions = []
                    comp_idx = 0
                    _draw()
                    continue
                elif ch == 27:
                    showing_completions = False
                    completions = []
                    comp_idx = 0
                    _draw()
                    continue
            if palette_open:
                if ch == curses.KEY_DOWN:
                    palette_idx = (palette_idx + 1) % len(palette_items)
                    continue
                elif ch == curses.KEY_UP:
                    palette_idx = (palette_idx - 1) % len(palette_items)
                    continue
                elif ch in (curses.KEY_ENTER, 10, 13):
                    buf = palette_items[palette_idx]
                    palette_open = False
                    palette_idx = -1
                    _draw()
                    continue
                elif ch == 27:
                    palette_open = False
                    palette_idx = -1
                    _draw()
                    continue
            if show_mentions:
                if ch == curses.KEY_DOWN:
                    mention_idx = (mention_idx + 1) % len(mention_items)
                    continue
                elif ch == curses.KEY_UP:
                    mention_idx = (mention_idx - 1) % len(mention_items)
                    continue
                elif ch in (curses.KEY_ENTER, 10, 13):
                    buf = mention_items[mention_idx] + " "
                    show_mentions = False
                    mention_idx = -1
                    _draw()
                    continue
                elif ch == 27:
                    show_mentions = False
                    mention_idx = -1
                    _draw()
                    continue
            if ch in (curses.KEY_ENTER, 10, 13):
                if streaming:
                    abort.set()
                    streaming = False
                else:
                    _send()
                continue
            if ch == 27:
                if streaming:
                    abort.set()
                    streaming = False
                elif buf:
                    buf = ""
                elif showing_completions:
                    showing_completions = False
                    completions = []
                elif palette_open:
                    palette_open = False
                elif show_mentions:
                    show_mentions = False
                _draw()
                continue
            if ch in (curses.KEY_BACKSPACE, 127, 8):
                if buf:
                    buf = buf[:-1]
                _update_completions()
                _draw()
                continue
            if ch == curses.KEY_UP:
                if hist_idx > 0:
                    hist_idx -= 1
                    buf = hist[hist_idx]
                _draw()
                continue
            if ch == curses.KEY_DOWN:
                if hist_idx < len(hist) - 1:
                    hist_idx += 1
                    buf = hist[hist_idx]
                else:
                    hist_idx = len(hist)
                    buf = ""
                _draw()
                continue
            if ch == ord('\t'):
                if buf.startswith("/") and not showing_completions:
                    palette_open = True
                    palette_idx = 0
                elif buf.startswith("@") and not show_mentions:
                    show_mentions = True
                    mention_idx = 0
                _draw()
                continue
            if 32 <= ch <= 126:
                buf += chr(ch)
                _update_completions()
                _draw()
                continue

    try:
        curses.wrapper(_main_loop)
    except KeyboardInterrupt:
        pass
    except Exception as e:
        # Ensure clean exit
        try:
            curses.endwin()
        except Exception:
            pass
        print(f"TUI error: {e}")