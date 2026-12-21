import json
import threading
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
