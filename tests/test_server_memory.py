import json
import threading
import urllib.error
import urllib.request

from llm_edge_runtime import ChatStore, MemoryStore, build_runtime_plan, detect_hardware
from llm_edge_runtime.server import create_server


def test_server_remember_memory_route(tmp_path):
    hw = detect_hardware()
    plan = build_runtime_plan(hw)
    store = ChatStore(str(tmp_path / "s.db"))
    memory = MemoryStore(str(tmp_path / "m.db"))
    srv = create_server("127.0.0.1", 0, "demo", "datanito-oss-1:1.5b-iq4_xs", hw, plan, store, memory_store=memory)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/memories/remember",
            data=json.dumps({"text": "remember that I prefer concise answers", "scope": "global"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
        assert body["key"] and body["value"]
        assert body["id"] in {m["id"] for m in memory.list_memories()}
    finally:
        srv.shutdown()


def test_web_search_rejects_non_integer_max_results(tmp_path):
    hw = detect_hardware()
    plan = build_runtime_plan(hw)
    store = ChatStore(str(tmp_path / "s.db"))
    srv = create_server("127.0.0.1", 0, "demo", "datanito-oss-1:1.5b-iq4_xs", hw, plan, store)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        bad_get = f"http://127.0.0.1:{port}/v1/web/search?q=python&max_results=abc"
        try:
            urllib.request.urlopen(bad_get, timeout=5)
            raise AssertionError("expected HTTP 400")
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
            assert "max_results" in json.loads(exc.read().decode("utf-8"))["error"]["message"]

        bad_post = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/web/search",
            data=json.dumps({"q": "python", "max_results": 2.5}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            urllib.request.urlopen(bad_post, timeout=5)
            raise AssertionError("expected HTTP 400")
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
            assert "max_results" in json.loads(exc.read().decode("utf-8"))["error"]["message"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_chat_rejects_malformed_sampling_params_with_400(tmp_path):
    hw = detect_hardware()
    plan = build_runtime_plan(hw)
    store = ChatStore(str(tmp_path / "s.db"))
    srv = create_server("127.0.0.1", 0, "demo", "datanito-oss-1:1.5b-iq4_xs", hw, plan, store)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        cases = [
            ({"temperature": "hot"}, "temperature"),
            ({"temperature": None}, "temperature"),
            ({"temperature": float("nan")}, "temperature"),
            ({"top_p": "wide"}, "top_p"),
            ({"frequency_penalty": False}, "frequency_penalty"),
            ({"max_tokens": None}, "max_tokens"),
            ({"max_tokens": 10.5}, "max_tokens"),
            ({"max_tokens": True}, "max_tokens"),
        ]
        for extra, field in cases:
            payload = {"messages": [{"role": "user", "content": "hi"}], **extra}
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            try:
                urllib.request.urlopen(req, timeout=5)
                raise AssertionError(f"expected HTTP 400 for {extra!r}")
            except urllib.error.HTTPError as exc:
                assert exc.code == 400, (extra, exc.code)
                error = json.loads(exc.read().decode("utf-8"))["error"]
                assert error["code"] == "invalid_parameter"
                assert field in error["message"]
    finally:
        srv.shutdown()
        srv.server_close()
