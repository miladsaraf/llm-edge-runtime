import subprocess
from types import SimpleNamespace

from llm_edge_runtime.cli import main


def test_pull_honors_endpoint_via_ollama_host(monkeypatch, capsys):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return SimpleNamespace(stdout="success\n", stderr="")

    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.setattr(subprocess, "run", fake_run)

    assert main(["pull", "llama3.2:3b", "--endpoint", "http://127.0.0.1:9999"]) == 0

    assert calls[0][0] == ["ollama", "pull", "llama3.2:3b"]
    assert calls[0][1]["check"] is True
    assert calls[0][1]["capture_output"] is True
    assert calls[0][1]["text"] is True
    assert calls[0][1]["env"]["OLLAMA_HOST"] == "http://127.0.0.1:9999"
    assert "success" in capsys.readouterr().out


def test_pull_without_endpoint_keeps_configured_ollama_host(monkeypatch):
    calls = []
    monkeypatch.setenv("OLLAMA_HOST", "http://10.0.0.5:11434")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kwargs: calls.append(kwargs) or SimpleNamespace(stdout="", stderr=""),
    )

    assert main(["pull", "qwen2.5:7b"]) == 0
    assert calls[0]["env"]["OLLAMA_HOST"] == "http://10.0.0.5:11434"


def test_pull_reports_missing_ollama(monkeypatch, capsys):
    def missing(*args, **kwargs):
        raise FileNotFoundError("ollama")

    monkeypatch.setattr(subprocess, "run", missing)

    assert main(["pull", "llama3.2:3b"]) == 1
    assert "ollama" in capsys.readouterr().err.lower()


def test_pull_propagates_ollama_failure(monkeypatch, capsys):
    def failed(cmd, **kwargs):
        raise subprocess.CalledProcessError(7, cmd, output="", stderr="pull failed")

    monkeypatch.setattr(subprocess, "run", failed)

    assert main(["pull", "llama3.2:3b"]) == 7
    assert "pull failed" in capsys.readouterr().err


def test_chat_stream_writes_deltas_reasoning_and_tool_calls(monkeypatch, capsys):
    events = [
        {"type": "reasoning", "content": "let me "},
        {"type": "reasoning", "content": "think"},
        {"type": "delta", "content": "Hel"},
        {"type": "delta", "content": "lo"},
        {
            "type": "final",
            "reply": "Hello",
            "tool_calls": [{"function": {"name": "read_file", "arguments": '{"path": "a.txt"}'}}],
        },
    ]

    def fake_stream(*args, **kwargs):
        yield from events

    def unexpected_generate_reply(*args, **kwargs):
        raise AssertionError("generate_reply must not run when --stream is set")

    monkeypatch.setattr("llm_edge_runtime.cli.stream_reply", fake_stream)
    monkeypatch.setattr("llm_edge_runtime.cli.generate_reply", unexpected_generate_reply)

    assert main(["chat", "hi", "--stream"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "<think>\nlet me think\n</think>\n\nHello\n"
    assert "Tool calls" in captured.err and "read_file" in captured.err


def test_chat_stream_respects_no_thinking(monkeypatch, capsys):
    def fake_stream(*args, **kwargs):
        yield {"type": "reasoning", "content": "hidden"}
        yield {"type": "delta", "content": "Visible"}
        yield {"type": "final", "reply": "Visible", "tool_calls": []}

    monkeypatch.setattr("llm_edge_runtime.cli.stream_reply", fake_stream)

    assert main(["chat", "hi", "--stream", "--no-thinking"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "Visible\n"
    assert "hidden" not in captured.out


def test_models_command_prints_recommended_models(monkeypatch, capsys):
    from llm_edge_runtime.profiler import ModelPreset

    preset = ModelPreset(
        "datanito-oss-1:1.5b-iq4_xs",
        "Datanito-OSS-1 1.5B (Ultra-Light, default)",
        "IQ4_XS",
        1.5,
        True,
        True,
        "Default model.",
    )
    monkeypatch.setattr("llm_edge_runtime.cli.detect_hardware", lambda: object())
    monkeypatch.setattr("llm_edge_runtime.cli.build_runtime_plan", lambda *args, **kwargs: object())
    monkeypatch.setattr("llm_edge_runtime.cli.recommend_models", lambda *args, **kwargs: [preset])

    assert main(["models"]) == 0
    output = capsys.readouterr().out
    assert output.startswith("datanito-oss-1:1.5b-iq4_xs")
    assert "1.5GB" in output and "IQ4_XS" in output
    assert "Datanito-OSS-1 1.5B (Ultra-Light, default)" in output
