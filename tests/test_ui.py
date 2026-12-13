"""Guards for the zero-dependency workstation UI.

The front-end is plain HTML/CSS/JS with no build step, so the most common
regression is drift between element ids in ``index.html`` and the ids bound by
``app.js``. This test serves the real assets and enforces that contract, plus
the OpenAI-compatible SSE field names the client must understand.
"""
import re
import threading
import urllib.request

from llm_edge_runtime import ChatStore, build_runtime_plan, detect_hardware
from llm_edge_runtime.server import create_server


def _get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=5) as resp:
        assert resp.status == 200
        return resp.read().decode("utf-8")


def test_ui_assets_and_js_binding_contract(tmp_path):
    hw = detect_hardware()
    plan = build_runtime_plan(hw)
    store = ChatStore(str(tmp_path / "ui.db"))
    srv = create_server("127.0.0.1", 0, "demo", "datanito-oss-1:1.5b-iq4_xs", hw, plan, store)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{port}"
        html = _get(f"{base}/")
        js = _get(f"{base}/static/app.js")
        css = _get(f"{base}/static/styles.css")
    finally:
        srv.shutdown()

    assert 'id="messages"' in html and 'id="modelSelectBtn"' in html
    assert "--bg:" in css and "data-theme" in html

    # Every id the client binds must exist in the served markup.
    start = js.index("const bind =")
    end = js.index("].forEach(id => bind(id));", start)
    block = js[start:end]
    bound = re.findall(r"'([A-Za-z0-9_]+)'", block[block.index("["):])
    html_ids = set(re.findall(r'id="([^"]+)"', html))
    assert bound, "no element ids found in the bind block"
    assert not (set(bound) - html_ids), f"stale bindings: {sorted(set(bound) - html_ids)}"

    # Every els.<key> the client touches must come from that bind block, or the
    # whole boot sequence dies on the first undefined element.
    referenced = set(re.findall(r"\bels\.([A-Za-z0-9_]+)", js))
    assert not (referenced - set(bound)), f"unbound element refs: {sorted(referenced - set(bound))}"

    # The SSE reader must parse OpenAI-style deltas, not event.type.
    assert "delta.content" in js
    assert "reasoning_content" in js
    assert "choices" in js
    assert "ev.type" not in js


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    channels = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def test_theme_text_tokens_meet_wcag_aa():
    """Small muted labels must stay legible in both themes (Lighthouse gates on this)."""
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "src/llm_edge_runtime/ui/styles.css").read_text()
    for theme in ("dark", "light"):
        block = re.search(rf'\[data-theme="{theme}"\]\s*\{{(.*?)\}}', css, re.S)
        assert block, f"missing {theme} token block"
        tokens = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", block.group(1)))
        for surface in ("bg", "bg-soft", "panel", "panel-2"):
            for text in ("faint", "muted", "text-2"):
                ratio = _contrast(tokens[text], tokens[surface])
                assert ratio >= 4.5, f"{theme}: --{text} on --{surface} is {ratio:.2f}:1"
