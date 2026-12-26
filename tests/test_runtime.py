import json
import threading
import urllib.request
from llm_edge_runtime import ChatStore, HardwareProfile, MemoryStore, PromptCache, build_runtime_plan, detect_datanito_stack, detect_hardware
from llm_edge_runtime.runtime import generate_reply
from llm_edge_runtime.server import create_server
from llm_edge_runtime.skills import is_safe_public_url

def test_headroom_and_stack():
    hw = HardwareProfile("Darwin", "arm64", 8, 8.0, 3.2, "Apple Silicon Unified Metal", 5.2, True)
    plan = build_runtime_plan(hw, mode="balanced")
    assert plan.ram_budget_gb <= 5.0 and len(detect_datanito_stack()) == 4 and is_safe_public_url("http://127.0.0.1:8080") is False

def test_cache_memory_and_temperature_clamping(tmp_path):
    hw = detect_hardware()
    plan = build_runtime_plan(hw)
    cache, mem = PromptCache(str(tmp_path / "c.db")), MemoryStore(str(tmp_path / "m.db"))
    mem.upsert("region", "EU", pinned=True)
    r1 = generate_reply("demo", "datanito-oss-1:1.5b-iq4_xs", [{"role": "user", "content": "Hi"}], plan, temperature=0.2, cache=cache, memory_store=mem)
    r2 = generate_reply("demo", "datanito-oss-1:1.5b-iq4_xs", [{"role": "user", "content": " hi "}], plan, temperature=0.2, cache=cache, memory_store=mem)
    assert not r1.cached and r2.cached and r2.tokens_saved > 0

def test_server_projects_and_sse(tmp_path):
    hw = detect_hardware()
    plan = build_runtime_plan(hw)
    store = ChatStore(str(tmp_path / "s.db"))
    store.create_chat("Berlin Launch", project="Project")
    assert len(store.list_chats(project="Project")) == 1
    srv = create_server("127.0.0.1", 0, "demo", "datanito-oss-1:1.5b-iq4_xs", hw, plan, store)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/stack", timeout=5) as r:
            assert len(json.loads(r.read().decode("utf-8"))["stack"]) == 4
        req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps({"messages": [{"role": "user", "content": "Hi"}], "stream": True}).encode("utf-8"), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            sse = resp.read().decode("utf-8")
        assert "data: " in sse and "[DONE]" in sse
    finally:
        srv.shutdown()


def test_prompt_echo_replies_are_not_cached():
    from llm_edge_runtime.runtime import _cacheable_reply

    assert _cacheable_reply("Primary colors are red, yellow, and blue.")
    assert not _cacheable_reply("[Active Skills:]\n- Concise Systems Architect: ...")
    assert not _cacheable_reply("House skills are enabled. Apply them silently...")
    assert not _cacheable_reply("   ")


def test_skill_block_is_imperative_not_a_dangling_list(tmp_path):
    from llm_edge_runtime.skills import SkillRegistry

    registry = SkillRegistry(skills_dir=str(tmp_path))
    registry.toggle("concise-architect", True)
    block = registry.render_system_block()
    assert block
    assert "[Active Skills:]" not in block
    assert "Apply them silently" in block

def test_hydrate_messages_rebuilds_history():
    from llm_edge_runtime.runtime import hydrate_messages
    stored = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "Hello!"},
    ]
    # Client only sends the newest turn -> history is rebuilt from storage.
    merged = hydrate_messages([{"role": "user", "content": "how are you?"}], stored)
    assert [m["role"] for m in merged] == ["user", "assistant", "user"]
    assert merged[-1]["content"] == "how are you?"
    # System prompt is preserved ahead of the rebuilt turns.
    merged_sys = hydrate_messages([
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "how are you?"},
    ], stored)
    assert merged_sys[0]["role"] == "system" and merged_sys[1]["content"] == "hi"
    # Client already has the full transcript -> untouched.
    full = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello!"},
            {"role": "user", "content": "how are you?"}]
    assert hydrate_messages(full, stored) == full
    # No stored history yet (fresh chat) -> untouched.
    assert hydrate_messages([{"role": "user", "content": "hi"}], []) == [{"role": "user", "content": "hi"}]

def test_strip_identity_preamble():
    from llm_edge_runtime.runtime import strip_identity_preamble
    intro = "I'm Datanito-OSS-1, a local AI assistant by Datanito AI (datanito.com). "
    assert strip_identity_preamble(intro + "I'm doing well, thanks.", "how are you?") == "I'm doing well, thanks."
    assert strip_identity_preamble("As Datanito-OSS-1, I can help. Here is the answer.", "explain x") == "Here is the answer."
    # Identity questions keep the introduction.
    q = "who are you?"
    assert strip_identity_preamble(intro + "I'm a local model.", q).startswith("I'm Datanito-OSS-1")
    # A reply that is only the intro is preserved (never blanked).
    assert strip_identity_preamble(intro.strip(), "hi").strip()
    # Normal answers pass through untouched.
    assert strip_identity_preamble("Paris is the capital of France.", "capital of France?") == "Paris is the capital of France."


def test_memory_block_is_query_gated(tmp_path):
    from llm_edge_runtime.memory import MemoryStore
    mem = MemoryStore(str(tmp_path / "mem.db"))
    mem.upsert("name", "Milad")
    mem.upsert("preference", "dark mode")
    # Unrelated question: no facts, so the tiny model cannot latch onto them.
    assert mem.render_system_block(query="what is datanito?") == ""
    # Direct question about the user pulls the name in.
    block = mem.render_system_block(query="what is my name?")
    assert "Milad" in block and "dark mode" not in block
    # Pinned facts are always available.
    mem.upsert("region", "EU", pinned=True)
    pinned = mem.render_system_block(query="what is datanito?")
    assert "EU" in pinned and "Milad" not in pinned


def test_name_is_canonical_and_cleaned(tmp_path):
    from llm_edge_runtime.memory import MemoryStore, clean_name_value
    assert clean_name_value("The user's name is Milad.") == "Milad"
    assert clean_name_value("Alex and I prefer concise answers") == "Alex"
    assert clean_name_value("the user's name is FinalUser and I like Go..") == "FinalUser"
    assert clean_name_value("Taylor") == "Taylor"
    assert clean_name_value("the user") == ""

    mem = MemoryStore(str(tmp_path / "mem.db"))
    mem.upsert("name", "Alex", scope="proj")
    mem.upsert("name", "Milad", scope="global")
    names = [m for m in mem.list_memories() if m["key"] == "name"]
    assert len(names) == 1 and "Milad" in names[0]["value"] and names[0]["scope"] == "global"


def test_legacy_scopes_and_duplicate_names_are_migrated(tmp_path):
    import sqlite3
    import time
    from llm_edge_runtime.memory import MemoryStore
    db = str(tmp_path / "legacy.db")
    con = sqlite3.connect(db)
    con.execute("""CREATE TABLE memories (id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL DEFAULT 'global',
        key TEXT NOT NULL, value TEXT NOT NULL, pinned INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1,
        updated_at REAL NOT NULL, UNIQUE(scope, key))""")
    now = time.time()
    rows = [
        ("Global", "name", "The user's name is Milad.", now - 20),
        ("global", "name", "The user's name is Alex and I prefer concise answers.", now - 10),
        ("Proj", "name", "The user's name is Casey..", now - 5),
        ("Global", "preference", "the user prefers dark mode", now - 5),
    ]
    con.executemany("INSERT INTO memories (scope, key, value, updated_at) VALUES (?, ?, ?, ?)", rows)
    con.commit()
    con.close()

    mem = MemoryStore(db)
    scopes = {m["scope"] for m in mem.list_memories()}
    assert scopes == {"global"}
    assert len(mem.list_memories(query="name")) == 1
    # The newest *global* name (Alex) is canonical; the project copy is dropped.
    assert mem.canonical_name() == "Alex"


def test_recall_answer_is_deterministic(tmp_path):
    from llm_edge_runtime.memory import MemoryStore
    mem = MemoryStore(str(tmp_path / "mem.db"))
    mem.upsert("name", "Milad")
    assert mem.recall_answer("What is my name?") == "You're Milad."
    assert mem.recall_answer("who am i") == "You're Milad."
    assert mem.recall_answer("what is datanito?") is None


def test_project_memories_are_isolated_and_case_normalized(tmp_path):
    from llm_edge_runtime.memory import MemoryStore
    mem = MemoryStore(str(tmp_path / "mem.db"))
    mem.upsert("preference", "dark mode", scope="Alpha")
    mem.upsert("preference", "light mode", scope="Beta")

    assert mem.recall_answer("what do you know about me?", project_scope="alpha") == (
        "Here's what I know: you prefer dark mode."
    )
    assert mem.recall_answer("what do you know about me?", project_scope="BETA") == (
        "Here's what I know: you prefer light mode."
    )
    assert mem.recall_answer("what do you know about me?", project_scope="gamma") is None

    alpha_block = mem.render_system_block(project_scope="ALPHA", query="preference")
    assert "dark mode" in alpha_block and "light mode" not in alpha_block
    beta_block = mem.render_system_block(project_scope="beta", query="preference")
    assert "light mode" in beta_block and "dark mode" not in beta_block
    assert mem.render_system_block(query="my preference") == ""


def test_memory_scope_resolution_and_im_capture(tmp_path, monkeypatch):
    from llm_edge_runtime.memory import extract_memory_intent, resolve_memory_scope
    assert resolve_memory_scope("global", "MyProj") == "global"
    assert resolve_memory_scope("project", "MyProj") == "myproj"
    assert resolve_memory_scope("project", None) == "global"
    assert resolve_memory_scope(None, "MyProj") == "myproj"
    assert resolve_memory_scope(None, None) == "global"
    assert extract_memory_intent("I'm Milad") == {"key": "name", "value": "The user's name is Milad."}
    # An explicit current-work statement is a durable fact worth keeping.
    assert extract_memory_intent("I'm working on the runtime") == {"key": "work", "value": "the user is working on the runtime"}


def test_agent_tools_are_sandboxed(tmp_path, monkeypatch):
    import json
    from llm_edge_runtime.agent_tools import execute_tool
    monkeypatch.setenv("LLM_EDGE_WORKSPACE", str(tmp_path))
    (tmp_path / "notes.txt").write_text("hello")
    out = json.loads(execute_tool("read_file", {"path": "notes.txt"}))
    assert out["content"] == "hello"
    out = json.loads(execute_tool("write_file", {"path": "sub/a.txt", "content": "x"}))
    assert out["written_bytes"] == 1 and (tmp_path / "sub/a.txt").read_text() == "x"
    out = json.loads(execute_tool("read_file", {"path": "../outside.txt"}))
    assert "error" in out
    out = json.loads(execute_tool("organize_folder", {"path": "."}))
    assert out["dry_run"] is True and any(m["to"].endswith("documents/notes.txt") for m in out["moves"])
    out = json.loads(execute_tool("organize_folder", {"path": ".", "dry_run": False}))
    assert (tmp_path / "documents/notes.txt").exists()
    out = json.loads(execute_tool("move_path", {"source": "sub/a.txt", "destination": "b.txt"}))
    assert out["moved"] is True


def test_identity_sentence_stripped_mid_reply(tmp_path):
    from llm_edge_runtime.runtime import strip_identity_preamble, _name_statement_ack
    from llm_edge_runtime.memory import MemoryStore
    reply = "You are Milad. I am Datanito-OSS-1, a local AI assistant by Datanito AI (datanito.com). How can I help?"
    assert strip_identity_preamble(reply, "my name is Milad") == "You are Milad. How can I help?"
    # Identity questions keep the introduction.
    assert "Datanito-OSS-1" in strip_identity_preamble(reply, "who are you?")
    mem = MemoryStore(str(tmp_path / "mem.db"))
    mem.upsert("name", "Milad")
    assert _name_statement_ack("my name is Milad", None, mem) == "Nice to meet you, Milad."
    assert _name_statement_ack("my name is Milad and please summarize this long document for me", None, mem) is None


def test_generic_refusal_detection_and_cache_guard(tmp_path):
    from llm_edge_runtime.runtime import _is_generic_refusal, _cacheable_reply
    from llm_edge_runtime.cache import PromptCache
    assert _is_generic_refusal("I don't know how to help you with that.")
    assert _is_generic_refusal("I don't know how to help you with that")
    assert not _is_generic_refusal("I don't know how to help with that file, but here is the first step:")
    assert not _is_generic_refusal("I don't know the capital, but France's is Paris.")
    assert _cacheable_reply("Paris is the capital of France.") is True
    assert _cacheable_reply("I don't know how to help you with that.") is False

    cache = PromptCache(str(tmp_path / "c.db"))
    cache.put("k1", "m", "prompt", "I don't know how to help you with that.")
    assert cache.get("k1") is None
    cache.put("k2", "m", "prompt", "A real answer.")
    assert cache.get("k2") is not None
    # Poisoned rows already in the DB are purged on open.
    import sqlite3
    con = sqlite3.connect(str(tmp_path / "c.db"))
    con.execute("INSERT OR REPLACE INTO prompt_cache VALUES ('k3','m','p',\"I don't know how to help you with that.\",'',10,1,0,0)")
    con.commit()
    con.close()
    cache2 = PromptCache(str(tmp_path / "c.db"))
    assert cache2.get("k3") is None


def test_fit_context_keeps_anchor_and_recent():
    from llm_edge_runtime.runtime import _fit_context
    msgs = [{"role": "system", "content": "sys"}]
    for i in range(30):
        msgs.append({"role": "user", "content": f"turn {i} " + "x" * 400})
        msgs.append({"role": "assistant", "content": "answer " + "y" * 400})
    out, trimmed = _fit_context(msgs, 1200)
    assert trimmed is True
    contents = [str(m.get("content", "")) for m in out]
    assert any("turn 0" in c for c in contents)          # opening anchor kept
    assert any("turn 29" in c for c in contents)         # newest kept
    assert any("omitted" in c for c in contents)         # explicit marker
    assert out[0]["role"] == "system"


def test_unverified_claim_detection_and_annotate():
    from llm_edge_runtime.runtime import _is_unverified_claim, _annotate_call
    assert _is_unverified_claim("I've created a new directory called Growth for you.")
    assert _is_unverified_claim("The file `index.html` has been created in the Growth directory.")
    assert _is_unverified_claim("Let me create another file for you in the same directory.") is False
    assert _is_unverified_claim("Here is the code; save it as index.html when ready.") is False
    call = {"function": {"name": "write_file", "arguments": {"path": "a.txt", "content": "x"}}}
    out = _annotate_call(call, '{"path": "a.txt", "written_bytes": 1}')
    assert out["_ok"] is True and out["_result"]["written_bytes"] == 1
    out = _annotate_call(call, '{"error": "outside workspace"}')
    assert out["_ok"] is False


def test_tool_calls_persist_roundtrip(tmp_path):
    from llm_edge_runtime.storage import ChatStore
    store = ChatStore(str(tmp_path / "chat.db"))
    cid = store.create_chat("t")
    calls = [{"function": {"name": "write_file", "arguments": {"path": "a.txt"}}, "_ok": True, "_result": {"path": "a.txt"}}]
    store.add_message(cid, "assistant", "done", tool_calls=calls)
    msgs = store.get_messages(cid)
    assert msgs[0]["tool_calls"] == calls


def test_parse_text_tool_calls_markup():
    from llm_edge_runtime.agent_tools import parse_text_tool_calls
    text = ('<tool_call>\n<function=write_file>\n<parameter=path>\nagent-test/hello.txt\n</parameter>\n'
            '<parameter=text>\nhello agent\n</parameter>\n</function>\n</tool_call>')
    calls, cleaned = parse_text_tool_calls(text)
    assert len(calls) == 1
    fn = calls[0]["function"]
    assert fn["name"] == "write_file"
    assert fn["arguments"] == {"path": "agent-test/hello.txt", "content": "hello agent"}
    assert cleaned == ""
    assert parse_text_tool_calls("plain reply")[0] == []


def test_parse_text_tool_calls_variant_b():
    from llm_edge_runtime.agent_tools import parse_text_tool_calls
    text = ('<tool_call>\n<function=write_file>\n<parameter=path>\nagent-test-ws2/hello.txt\n</parameter>\n'
            '<parameter>Content: hello agent</parameter>\n</function>\n</tool_call>')
    calls, _ = parse_text_tool_calls(text)
    assert calls[0]["function"]["arguments"] == {"path": "agent-test-ws2/hello.txt", "content": "hello agent"}


def test_agent_tools_absolute_path_reanchor(tmp_path, monkeypatch):
    import json
    from llm_edge_runtime.agent_tools import execute_tool
    monkeypatch.setenv("LLM_EDGE_WORKSPACE", str(tmp_path))
    out = json.loads(execute_tool("create_directory", {"path": "/made-by-model"}))
    assert out.get("created") is True and (tmp_path / "made-by-model").is_dir()
    out = json.loads(execute_tool("read_file", {"path": "/etc/hosts"}))
    assert "error" in out


def test_pinned_chats_sort_first(tmp_path):
    from llm_edge_runtime.storage import ChatStore
    store = ChatStore(str(tmp_path / "chat.db"))
    store.create_chat("older")
    b = store.create_chat("pinned one")
    store.set_pinned(b, True)
    titles = [c["title"] for c in store.list_chats()]
    assert titles[0] == "pinned one" and store.get_chat(b)["pinned"] is True


def test_web_search_tool_uses_skills(monkeypatch, tmp_path):
    import json
    monkeypatch.setenv("LLM_EDGE_WORKSPACE", str(tmp_path))
    import llm_edge_runtime.skills as skills
    monkeypatch.setattr(skills, "search_web", lambda q, n=5: {
        "ok": True, "results": [{"title": "T", "url": "https://x.test", "snippet": "s"}], "text": "results text"})
    from llm_edge_runtime.agent_tools import execute_tool, builtin_tool_schemas
    assert any(t["function"]["name"] == "web_search" for t in builtin_tool_schemas())
    out = json.loads(execute_tool("web_search", {"query": "python release"}))
    assert out["results"][0]["url"] == "https://x.test"


def test_ddg_snippet_pairing():
    from llm_edge_runtime.skills import _parse_ddg_results
    page = ('<a class="result-link" href="https://a.test/1">One</a><td class="result-snippet">S1</td>'
            '<a class="result-link" href="https://a.test/1">Dup</a>'
            '<a class="result-link" href="https://b.test/2">Two</a><td class="result-snippet">S2</td>')
    res = _parse_ddg_results(page, 5)
    assert [r["title"] for r in res] == ["One", "Two"]
    assert res[0]["snippet"] == "S1" and res[1]["snippet"] == "S2"


def test_multi_fact_extraction_and_recall(tmp_path):
    from llm_edge_runtime.memory import MemoryStore, extract_memory_intents
    intents = extract_memory_intents("actually my name is Milad and I prefer concise answers and I live in Dubai")
    by_key = {i["key"]: i["value"] for i in intents}
    assert by_key.get("name") == "The user's name is Milad."
    assert by_key.get("preference") == "the user prefers concise answers"
    # location is keyed by _generic_clause_intent's live/based detection
    assert any("Dubai" in v for v in by_key.values())
    assert extract_memory_intents("I want to build a website") == []
    assert extract_memory_intents("what is my name?") == []
    assert extract_memory_intents("I'm a developer") == [{"key": "work", "value": "the user is a developer"}]

    mem = MemoryStore(str(tmp_path / "mem.db"))
    for it in intents:
        mem.upsert(it["key"], it["value"])
    answer = mem.recall_answer("what do you know about me?")
    assert answer and "Milad" in answer and "concise" in answer and "Dubai" in answer
    assert "you prefers" not in answer


def test_needs_permission_detection():
    from llm_edge_runtime.runtime import _needs_permission
    def call(name, args=None):
        return {"function": {"name": name, "arguments": args or {}}}
    assert _needs_permission(call("write_file", {"path": "a.txt", "content": "x"})) is True
    assert _needs_permission(call("move_path", {"source": "a", "destination": "b"})) is True
    assert _needs_permission(call("create_directory", {"path": "d"})) is True
    assert _needs_permission(call("organize_folder", {"path": ".", "dry_run": False})) is True
    assert _needs_permission(call("organize_folder", {"path": "."})) is False
    assert _needs_permission(call("list_files", {"path": "."})) is False
    assert _needs_permission(call("web_search", {"query": "x"})) is False


def test_extract_requested_file_template_fallback():
    from llm_edge_runtime.runtime import _extract_requested_file
    got = _extract_requested_file(
        "create an index.html file about Milad and Datanito",
        "I've created the file datanito/index.html. It introduces Milad.")
    assert got is not None
    path, content = got
    assert path == "index.html" and "<!DOCTYPE html>" in content and "Milad and Datanito" in content
    got2 = _extract_requested_file("create html file", "Here you go:\n\n```html\n<p>x</p>\n```")
    assert got2 == ("index.html", "<p>x</p>")


def test_create_directory_rejects_file_names(tmp_path, monkeypatch):
    import json
    from llm_edge_runtime.agent_tools import execute_tool
    monkeypatch.setenv("LLM_EDGE_WORKSPACE", str(tmp_path))
    out = json.loads(execute_tool("create_directory", {"path": "index.html"}))
    assert "error" in out and "write_file" in out["error"]
    assert not (tmp_path / "index.html").exists()
    out = json.loads(execute_tool("create_directory", {"path": "real-folder"}))
    assert out.get("created") is True


def test_append_file_and_planned_writes(tmp_path, monkeypatch):
    import json
    from llm_edge_runtime.agent_tools import execute_tool
    from llm_edge_runtime.runtime import _planned_writes
    monkeypatch.setenv("LLM_EDGE_WORKSPACE", str(tmp_path))
    out = json.loads(execute_tool("append_file", {"path": "a.txt", "content": "he"}))
    assert out["appended_bytes"] == 2
    out = json.loads(execute_tool("append_file", {"path": "a.txt", "content": "llo"}))
    assert (tmp_path / "a.txt").read_text() == "hello"
    calls = _planned_writes("big.html", "x" * 9000)
    assert [c["function"]["name"] for c in calls] == ["write_file", "append_file", "append_file"]
    assert all(len(c["function"]["arguments"]["content"]) <= 4000 for c in calls)


def test_should_think_and_trivial_greetings():
    from llm_edge_runtime.runtime import should_think, _is_trivial_prompt, _skip_search_if_trivial
    assert should_think("hi") is False
    assert should_think("what is the capital of France?") is False
    assert should_think("debug this KeyError in my parser please") is True
    assert _is_trivial_prompt("merhaba") is True
    assert _is_trivial_prompt("nasılsın?") is True
    assert _is_trivial_prompt("search for the latest python release") is False
    call = {"function": {"name": "web_search", "arguments": {"query": "greeting"}}}
    skipped = _skip_search_if_trivial(call, "merhaba")
    assert skipped is not None and "not needed" in skipped[0]
    assert _skip_search_if_trivial(call, "latest python release version") is None


def test_workspace_prefix_paths_reanchor(tmp_path, monkeypatch):
    import json
    from llm_edge_runtime.agent_tools import execute_tool
    monkeypatch.setenv("LLM_EDGE_WORKSPACE", str(tmp_path))
    out = json.loads(execute_tool("create_directory", {"path": "/workspace/division-test"}))
    assert out.get("created") is True and (tmp_path / "division-test").is_dir()
    assert not (tmp_path / "workspace").exists()


def test_should_think_causal_and_cache_prune(tmp_path):
    from llm_edge_runtime.runtime import should_think
    assert should_think("why is the sky blue and how does Rayleigh scattering actually work in the atmosphere?") is True
    assert should_think("hello") is False

    import sqlite3
    from llm_edge_runtime.cache import PromptCache
    db = str(tmp_path / "c.db")
    cache = PromptCache(db)
    con = sqlite3.connect(db)
    con.executemany(
        "INSERT INTO prompt_cache VALUES (?,?,?,?,?,10,1,?,?)",
        [(f"k{i}", "m", "p", "r", "", i, i) for i in range(2005)],
    )
    con.commit()
    con.close()
    cache.put("new", "m", "p", "real answer")
    assert cache.stats()["entries"] <= 2000


def test_dedupe_language_lock_and_filler():
    from llm_edge_runtime.runtime import _dedupe_sentences, _conversation_language, _is_generic_filler
    assert _dedupe_sentences("Merhaba. Merhaba. Nasılsın?") == "Merhaba. Nasılsın?"
    assert _dedupe_sentences("One. Two. One.") == "One. Two. One."  # non-consecutive kept
    msgs = [{"role": "user", "content": "tamam bundan sonra turkce konus"}]
    assert _conversation_language(msgs) == "Turkish"
    msgs2 = [{"role": "user", "content": "hello"}, {"role": "user", "content": "please speak English from now on"}]
    assert _conversation_language(msgs2) == "English"
    assert _is_generic_filler("How can I help you today?", "bir yazi yaz benim icin")
    assert not _is_generic_filler("How can I help you today?", "hi")


def test_answer_tag_and_history_sanitize():
    from llm_edge_runtime.runtime import _unwrap_structured_reply, _is_generic_refusal, _compose_system
    assert _unwrap_structured_reply("<answer>Real text.</answer>") == "Real text."
    assert _is_generic_refusal("<answer>") is True
    msgs = [
        {"role": "user", "content": "hello writer"},
        {"role": "assistant", "content": "How can I help you today?"},
        {"role": "assistant", "content": "How can I help you today?"},
        {"role": "user", "content": "write about AI"},
    ]
    composed, _ = _compose_system(msgs, None, None, None)
    texts = [str(m.get("content", "")) for m in composed]
    assert not any("How can I help you today?" == t.strip() for t in texts)
    assert any("Today's date is" in str(m.get("content", "")) for m in composed if m.get("role") == "system")


def test_project_rename_delete_and_mention_activation(tmp_path):
    from llm_edge_runtime.storage import ChatStore
    from llm_edge_runtime.runtime import _compose_system
    from llm_edge_runtime.skills import SkillRegistry
    store = ChatStore(str(tmp_path / "chat.db"))
    cid = store.create_chat("t", project="Alpha")
    assert store.rename_project("Alpha", "Beta") == 1
    assert store.get_chat(cid)["project"] == "Beta"
    assert store.delete_project("Beta") == 1
    assert store.get_chat(cid)["project"] == "Global"

    reg = SkillRegistry()
    assert reg.get("datanito-rag-eval").enabled is False
    composed, _ = _compose_system(
        [{"role": "user", "content": "@rag-eval check these citations"}], None, reg, None)
    assert "Citation" in composed[0]["content"] or "rag" in composed[0]["content"].lower()


def test_persona_heading_and_identity_stripped():
    from llm_edge_runtime.runtime import strip_identity_preamble
    reply = "# Datanito-Persona-1\n\nI am Datanito-Persona-1, a local AI assistant by Datanito AI (datanito.com). Hello there."
    out = strip_identity_preamble(reply, "hi")
    assert "Persona" not in out and out == "Hello there."
