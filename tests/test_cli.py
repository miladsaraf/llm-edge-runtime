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
