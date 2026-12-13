<p align="center"><img src="assets/banner.svg" alt="LLM Edge Runtime by Datanito" width="100%"></p>

<p align="center">
  <a href="https://github.com/datanito/llm-edge-runtime/actions/workflows/ci.yml"><img src="https://github.com/datanito/llm-edge-runtime/actions/workflows/ci.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/badge/version-0.12.11-2563eb?style=flat-square" alt="version">
  <img src="https://img.shields.io/badge/python-3.9%2B-3776ab?style=flat-square" alt="Python">
  <img src="https://img.shields.io/badge/license-Apache--2.0-green?style=flat-square" alt="Apache-2.0">
  <img src="https://img.shields.io/badge/runtime%20dependencies-zero-brightgreen?style=flat-square" alt="Zero runtime dependencies">
  <a href="https://huggingface.co/datanito/Datanito-OSS-1-1.5B"><img src="https://img.shields.io/badge/model-Datanito--OSS--1--1.5B-yellow?style=flat-square" alt="Model on Hugging Face"></a>
</p>

<p align="center"><b>Your own AI lab, on your own machine.</b><br>
A private local AI workstation by <a href="https://datanito.com">Datanito</a> — chat with persistent memory, see images, search the web, and create real files with permission-gated agent tools. Nothing leaves your computer.</p>

<p align="center"><img src="assets/ui.png" alt="LLM Edge Runtime web UI: sidebar, chat composer and starter prompts" width="100%"></p>

<p align="center"><img src="assets/demo.gif" alt="LLM Edge Runtime demo: chatting and switching conversations" width="100%"></p>

<p align="center"><a href="assets/demo.webm">Watch the 23-second demo (WebM)</a></p>

## What it does

LLM Edge Runtime sits in front of your local model server (llama.cpp, Ollama or vLLM) and turns it into a complete workstation:

| Capability | Details |
| :-- | :-- |
| **Chat workstation** | Hash-linkable conversations (`#/chat/<id>`), pinning, edit-and-resend, regenerate, projects, dark/light themes, full keyboard shortcuts |
| **Memory that sticks** | Name, preferences, work and location are captured from natural sentences ("actually my name is… and I live in…"), de-duplicated, query-gated into the prompt, and self-recall questions are answered from storage — never invented |
| **Vision** | Attach images and ask about them (needs the model projector, see Quick start) |
| **Agent tools** | Create/write/append/move/organize files, list and read — sandboxed to one workspace, observable tool cards, Finder reveal, and an optional **ask-first permission mode** that shows a minimal prompt on top of the composer before anything changes |
| **Web, self-serve** | `@search` and `@web` in the composer (bare domains welcome), plus server-side auto-search for clearly time-sensitive questions and a `web_search` tool the model can call itself in Agent mode |
| **Effort control** | Instant / Balanced / Deep thinking from the composer dropdown (with level meter), tied to Eco/Balanced/Performance resource modes; Balanced routes reasoning only to prompts that benefit, and a configurable reasoning budget caps runaway thinking |
| **OpenAI-compatible API** | `/v1/chat/completions` with SSE streaming, prompt cache, RAM governor, zero runtime dependencies; binds to `127.0.0.1` by default |
| **Guardrails stack-ready** | Detects the Datanito privacy/grounding/oversight packages when installed |

<p align="center"><img src="assets/flow.svg" alt="Architecture: surfaces, runtime core, agent tools, backends" width="100%"></p>

## Quick start

**1. Get the model** — [Datanito-OSS-1-1.5B on Hugging Face](https://huggingface.co/datanito/Datanito-OSS-1-1.5B): the GGUF (~1.2 GB) and its vision projector (~640 MB).

**2. Start the backend** (llama.cpp shown; Ollama/vLLM work too):

```bash
llama-server -m datanito-oss-1-1.5b-iq4_xs.gguf --mmproj datanito-oss-1-1.5b.mmproj \
  --jinja --reasoning-format deepseek -c 8192 -ngl 999 -fa on -ctk q8_0 -ctv q8_0 --port 8080
```

**3. Install and run the runtime:**

```bash
curl -fsSL https://raw.githubusercontent.com/datanito/llm-edge-runtime/main/install.sh | sh
# …or manually:
pip install git+https://github.com/datanito/llm-edge-runtime.git
llm-edge doctor   # hardware, RAM plan, recommended backend command
llm-edge up --backend llamacpp --endpoint http://127.0.0.1:8080 --model datanito-oss-1:1.5b-iq4_xs
```

Open **http://127.0.0.1:8787** — the composer autofocuses; press the wrench button to enable Agent mode when you want files created.

Try it without any model: `llm-edge up --backend demo`. Headless/API use:

```python
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:8787/v1", api_key="local")
print(client.chat.completions.create(
    model="datanito-oss-1:1.5b-iq4_xs",
    messages=[{"role": "user", "content": "Hello"}]).choices[0].message.content)
```

## Performance, honestly

The runtime adds no GPU work of its own — speed comes from reuse and routing: `cache_prompt` KV reuse across turns, an exact-match prompt cache (repeat questions answer in ~0.0s), effort routing that skips reasoning tokens on simple prompts, and a RAM governor (q8_0 KV cache, flash attention, plan-sized batches). On a 16 GB Apple Silicon machine the bundled 1.5B answers simple turns in ~1s and generates at roughly **40–60 tok/s**; long-form writing and images are slower. The same stack runs on **NVIDIA (CUDA), AMD, Intel GPUs, and CPU-only machines** through llama.cpp — the governor detects RAM/VRAM and sizes budgets accordingly. The gateway's own overhead with the demo backend (no model) is measured below — reproduce with `python benchmarks/bench.py`:

<p align="center"><img src="assets/benchmark.svg" alt="Measured overhead" width="100%"></p>

## How it compares

| | LLM Edge Runtime | Raw llama.cpp server | Cloud chatbots |
| :-- | :-- | :-- | :-- |
| Runs 100% on your hardware | Yes | Yes | No |
| Persistent memory & projects | Built in | No | Platform-dependent |
| Agent file tools with permission prompts | Yes | No | Varies / none |
| Vision (images) | Yes | With projector | Yes |
| Web search built in | Yes | No | Yes |
| Cost after download | $0 | $0 | Subscription / per-token |

## Security & privacy

- **Local by default:** binds to `127.0.0.1`, no telemetry, memory/chats/tools stay on your disk (`~/.llm-edge-runtime`).
- **Sandboxed agent:** every file path is resolved inside one workspace root; system locations are blocked, sizes are capped, and there is no delete tool.
- **Ask-first permissions:** mutating operations can require your explicit Allow/Deny in the composer before anything changes.
- **Hardened fetching:** SSRF-guarded web fetch/search (public-IP checks, redirect re-validation, size caps); secrets/PII-shaped text is rejected from memory.
- **EU-ready:** designed for GDPR-aligned local processing (data stays on your infrastructure) and EU AI Act transparency documented in the model card. See [SECURITY.md](SECURITY.md) for reporting and the full security model.

## Models

- **Datanito-OSS-1 1.5B (ready):** [Hugging Face](https://huggingface.co/datanito/Datanito-OSS-1-1.5B) — IQ4_XS GGUF + vision projector. This is the release to use today; the runtime defaults to it.
- Any model your backend already serves works too (`--model <name>`); see [docs/DISTRIBUTION-AND-MODEL-CARD.md](docs/DISTRIBUTION-AND-MODEL-CARD.md) for the honest distribution status and [docs/LAUNCH.md](docs/LAUNCH.md) for the publish/marketing kit.

## FAQ

**What hardware do I need?** Any modern laptop or desktop: Apple Silicon, NVIDIA/AMD/Intel GPUs, or CPU-only — the bundled 1.5B (IQ4_XS, ~1.2 GB) was verified on a 16 GB Apple Silicon machine and fits smaller budgets via the Eco governor. Bigger models you serve yourself follow your backend's memory rules (llama.cpp partial offload `-ngl` splits layers between GPU and system RAM).

**Is anything sent to the cloud?** No — inference, memory, and tools are local. Network egress happens only when you invoke web search/fetch or download a model.

**Why is it fast for a gateway?** `cache_prompt` KV reuse across turns, an exact-match prompt cache, effort routing (reasoning tokens only when they help), a hard reasoning budget, and q8_0 KV cache with flash attention — the measured numbers above are from this stack, not the raw engine alone.

**Can my existing tools/agents use it?** Yes — anything that speaks the OpenAI API can point at `http://127.0.0.1:8787/v1`, and Agent mode tools are also offered to API clients that pass `tools` natively.

## Limits

- A 1.5B model is a 1.5B model: long reasoning, very long documents and exact arithmetic will degrade — the runtime mitigates (routing, retries, grounded search) but can't repeal scale. Vision is experimental at this size.
- No authentication by default; if you bind beyond localhost, set `--api-key` behind a proper reverse proxy.
- The prompt cache returns stored answers for identical prompts; regenerate bypasses it, and answers that must always be fresh should disable the cache.
- Not on PyPI yet; install from GitHub.

## By Datanito

Built by [Datanito](https://datanito.com) — applied AI: models, Quanta and Nito products, and agentic workflows. Companion guardrail packages (privacy shielding, RAG grounding checks, agent oversight) plug into the skills system when installed; see the [Datanito stack on GitHub](https://github.com/datanito).

## License

Apache-2.0. Copyright (c) 2026 [Milad Saraf](https://miladsaraf.com), [Datanito](https://datanito.com). See [LICENSE](LICENSE). The code is Apache-2.0; the LLM Edge Runtime and Datanito names and logo are reserved trademarks (see [NOTICE](NOTICE)) and may not be reused to brand a derivative work. Questions and security reports: info@miladsaraf.com (see [SECURITY.md](SECURITY.md)).

*Attribution & roadmap: Datanito-OSS-1 1.5B is a fine-tune of Qwen/Qwen3.5-2B (Apache-2.0); full provenance on its Hugging Face card. Larger sizes are planned for a later release — training pipeline: [Datanito-OSS-models](https://github.com/miladsaraf/Datanito-OSS-models).*
