import json
import threading
import urllib.request

from llm_edge_runtime import ChatStore, HardwareProfile, PromptCache, build_runtime_plan, detect_hardware, recommend_models
from llm_edge_runtime.runtime import generate_reply, normalize_messages, split_thinking, to_backend_messages
from llm_edge_runtime.server import create_server

TOOLS = [{"type": "function", "function": {"name": "get_weather", "parameters": {
    "type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}}]


def _plan():
    return build_runtime_plan(detect_hardware())


def test_demo_tool_call_flow():
    r = generate_reply("demo", "datanito-oss-1:1.5b-iq4_xs", [{"role": "user", "content": "weather in Berlin?"}], _plan(), temperature=0.0, tools=TOOLS)
    assert r.finish_reason == "tool_calls"
    assert r.tool_calls and r.tool_calls[0]["function"]["name"] == "get_weather"
    assert isinstance(r.tool_calls[0]["function"]["arguments"], dict)


def test_cache_bypassed_for_tools_and_used_for_plain_text(tmp_path):
    cache = PromptCache(str(tmp_path / "c.db"))
    plan = _plan()
    msgs = [{"role": "user", "content": "Hi"}]
    r1 = generate_reply("demo", "m", msgs, plan, temperature=0.2, cache=cache, tools=TOOLS)
    r2 = generate_reply("demo", "m", msgs, plan, temperature=0.2, cache=cache, tools=TOOLS)
    assert not r1.cached and not r2.cached  # tool requests never served from cache
    r3 = generate_reply("demo", "m", msgs, plan, temperature=0.2, cache=cache)
    r4 = generate_reply("demo", "m", [{"role": "user", "content": " hi "}], plan, temperature=0.2, cache=cache)
    assert not r3.cached and r4.cached
    r5 = generate_reply("demo", "m", msgs, plan, temperature=0.2, cache=cache, enable_thinking=True)
    r6 = generate_reply("demo", "m", msgs, plan, temperature=0.2, cache=cache, enable_thinking=True)
    assert not r5.cached and not r6.cached  # explicit thinking toggle bypasses cache too


def test_normalize_preserves_tool_fields():
    msgs = normalize_messages([
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{\"a\":1}"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "f", "content": "result"},
    ])
    assert msgs[0]["tool_calls"][0]["id"] == "c1"
    assert msgs[1]["tool_call_id"] == "c1" and msgs[1]["name"] == "f"


def test_backend_message_conversion():
    msgs = normalize_messages([
        {"role": "user", "content": [{"type": "text", "text": "look"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "f", "arguments": {"a": 1}}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "f", "content": "42"},
    ])
    ollama = to_backend_messages("ollama", msgs)
    assert ollama[0]["images"] == ["AAAA"]
    assert isinstance(ollama[1]["tool_calls"][0]["function"]["arguments"], dict)  # Ollama wants an object
    assert ollama[2]["tool_call_id"] == "c1"
    lc = to_backend_messages("llamacpp", msgs)
    assert lc[0]["content"][1]["type"] == "image_url"  # OpenAI-style parts
    assert isinstance(lc[1]["tool_calls"][0]["function"]["arguments"], str)  # wire format uses a JSON string
    assert lc[2]["tool_call_id"] == "c1"


def test_split_thinking_variants():
    assert split_thinking("<think>abc</think>done") == ("done", "abc")
    assert split_thinking("plain") == ("plain", "")


def test_server_tool_call_response(tmp_path):
    hw = detect_hardware()
    plan = build_runtime_plan(hw)
    store = ChatStore(str(tmp_path / "s.db"))
    srv = create_server("127.0.0.1", 0, "demo", "datanito-oss-1:1.5b-iq4_xs", hw, plan, store)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/chat/completions",
            data=json.dumps({"messages": [{"role": "user", "content": "weather?"}], "tools": TOOLS, "tool_choice": "auto", "enable_thinking": False, "temperature": 0.0}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        choice = body["choices"][0]
        assert choice["finish_reason"] == "tool_calls"
        assert choice["message"]["tool_calls"][0]["function"]["name"] == "get_weather"
        assert body["usage"]["total_tokens"] == body["usage"]["prompt_tokens"] + body["usage"]["completion_tokens"]
        # invalid tools payload is rejected
        bad = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/chat/completions",
            data=json.dumps({"messages": [{"role": "user", "content": "x"}], "tools": "nope"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            urllib.request.urlopen(bad, timeout=5)
            raise AssertionError("expected 400")
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
    finally:
        srv.shutdown()


def test_profiler_datanito_family_presets():
    hw = HardwareProfile("Darwin", "arm64", 8, 16.0, 8.0, "Apple Silicon Unified Metal", 10.0, True)
    plan = build_runtime_plan(hw, mode="balanced")
    ids = [m.id for m in recommend_models(hw, plan)]
    datanito_ids = [i for i in ids if i.startswith("datanito-oss-1:")]
    assert set(datanito_ids) == {"datanito-oss-1:1.5b-iq4_xs", "datanito-oss-1:3b-q4_k_m", "datanito-oss-1:7b-q4_k_m"}
    # a tight 2 GB cap fits only the ultra-light 1.5b release
    small = HardwareProfile("Darwin", "arm64", 8, 8.0, 3.2, "Apple Silicon Unified Metal", 5.2, True)
    eco_plan = build_runtime_plan(small, mode="eco", max_ram_gb=2.0)
    eco_ids = [m.id for m in recommend_models(small, eco_plan) if m.id.startswith("datanito-oss-1:")]
    assert eco_ids == ["datanito-oss-1:1.5b-iq4_xs"]
