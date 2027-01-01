<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/banner.jpg" alt="LLM Edge Runtime by Datanito — private local AI workstation" width="100%"></p>

<p align="center">
  <a href="https://pypi.org/project/llm-edge-runtime/"><img src="https://img.shields.io/pypi/v/llm-edge-runtime?color=3776ab&label=pypi" alt="pypi"></a>
  <a href="https://github.com/miladsaraf/llm-edge-runtime/actions/workflows/ci.yml"><img src="https://github.com/miladsaraf/llm-edge-runtime/actions/workflows/ci.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/badge/version-1.0.0-2563eb?style=flat-square" alt="version">
  <img src="https://img.shields.io/badge/python-3.9%2B-3776ab?style=flat-square" alt="Python">
  <img src="https://img.shields.io/badge/license-Apache--2.0-green?style=flat-square" alt="Apache-2.0">
  <img src="https://img.shields.io/badge/runtime%20dependencies-zero-brightgreen?style=flat-square" alt="Zero runtime dependencies">
  <img src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey?style=flat-square" alt="Platforms">
  <a href="https://huggingface.co/datanito/Datanito-OSS-1-1.5B"><img src="https://img.shields.io/badge/model-Datanito--OSS--1--1.5B-yellow?style=flat-square" alt="Model on Hugging Face"></a>
</p>

<p align="center"><b>English</b> | <a href="https://github.com/miladsaraf/llm-edge-runtime/blob/main/README.de.md">Deutsch</a> · <a href="https://github.com/miladsaraf/llm-edge-runtime/blob/main/docs/de/README.md">Deutsche Kurzbeschreibung</a></p>

<p align="center"><b>Your own AI lab, on your own machine.</b><br>
A private local AI workstation by <a href="https://datanito.com">Datanito</a> — chat with persistent memory, inspect images, search the web, run permission-gated file tools, and plug in any OpenAI-compatible model. Nothing leaves your computer unless you ask it to.</p>

<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/docs/llm-edge-runtime.gif" alt="LLM Edge Runtime demo: local chat, agent file creation, grounded web search and theme switching — dark themed, monospace font, results shown in terminal style" width="100%"></p>

<details>
<summary>UI preview &amp; WebM demo</summary>

<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/ui.png" alt="LLM Edge Runtime web UI: sidebar, chat composer and starter prompts" width="100%"></p>

<p align="center"><a href="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/demo.webm">Watch the demo (WebM)</a></p>

</details>

## What it does

LLM Edge Runtime sits in front of your model server — `llama.cpp`, Ollama, vLLM, or any OpenAI-compatible provider — and turns it into a complete, cross-platform workstation:

| Capability | Details |
| :-- | :-- |
| **Chat workstation** | Hash-linkable conversations (`#/chat/<id>`), pinning, edit-and-resend, regenerate, projects, dark/light themes, full keyboard shortcuts |
| **Any model, local or remote** | Run the bundled 1.5B locally, or add OpenAI, OpenRouter, Groq, Together, LM Studio, LocalAI, or a company gateway in Settings → Model → External providers. The model menu routes each request to the right endpoint |
| **Memory that sticks** | Captures name, preferences, work, and location from natural sentences, de-duplicates entries, query-gates context into prompts, and answers recall questions strictly from storage |
| **Vision** | Attach images and ask questions locally (requires the model projector; see Quick start) |
| **Sandboxed agent tools** | Create, write, append, move, list, and read files inside one workspace root with observable tool cards, file-manager reveal, and an optional **ask-first permission mode** |
| **Self-serve web search** | `@search` and `@web` in the composer (bare domains supported), auto-search for time-sensitive queries, and a `web_search` tool in Agent mode |
| **Effort & RAM governor** | Instant / Balanced / Deep thinking paired with Eco / Balanced / Performance resource modes, skipping reasoning tokens on simple turns and capping runaway thinking |
| **Drop-in OpenAI API** | `/v1/chat/completions` with SSE streaming, prompt cache, zero runtime dependencies, and `127.0.0.1` binding by default |
| **Guardrails stack-ready** | Detects the Datanito privacy, RAG grounding, and agent oversight packages when installed |

<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/flow.svg" alt="Architecture: surfaces, runtime core, agent tools, backends" width="100%"></p>

## Quick start

**1. Get the model** — [Datanito-OSS-1-1.5B on Hugging Face](https://huggingface.co/datanito/Datanito-OSS-1-1.5B): the GGUF (1.23 GB) and its vision projector (668 MB).

**2. Start the backend** (`llama.cpp` shown; Ollama and vLLM work too):

```bash
llama-server -m datanito-oss-1-1.5b-iq4_xs.gguf --mmproj datanito-oss-1-1.5b.mmproj \
  --jinja --reasoning-format deepseek -c 8192 -ngl 999 -fa on -ctk q8_0 -ctv q8_0 --port 8080
```

**3. Install and run the runtime:**

```bash
curl -fsSL https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/install.sh | sh
# …or manually:
pip install llm-edge-runtime
llm-edge doctor   # hardware, RAM plan, recommended backend command
llm-edge up --backend llamacpp --endpoint http://127.0.0.1:8080 --model datanito-oss-1:1.5b-iq4_xs
```

Open **http://127.0.0.1:8787** — the composer autofocuses; press the wrench button to enable Agent mode when you want files created.

Try it without any model using `llm-edge up --backend demo`, or point any existing OpenAI SDK client at `http://127.0.0.1:8787/v1`:

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8787/v1", api_key="local")
print(
    client.chat.completions.create(
        model="datanito-oss-1:1.5b-iq4_xs",
        messages=[{"role": "user", "content": "Hello"}],
    ).choices[0].message.content
)
```

## Bring your own model provider

The runtime is not tied to Datanito models. Add any endpoint that speaks the OpenAI API:

**In the UI** — Settings → Model → *External providers*: name, base URL, model id, optional API key → **Add provider**. It appears in the model menu; picking it sends that conversation's requests to the provider while the rest of the app keeps working locally.

**From the CLI:**

```bash
# OpenAI
llm-edge up --backend openai --endpoint https://api.openai.com --model gpt-4o-mini

# A local LM Studio / LocalAI / vLLM server
llm-edge up --backend openai --endpoint http://127.0.0.1:1234 --model local-model
```

Keys are stored only in `~/.llm-edge-runtime/providers.json` (mode `0600`), masked in every API response, and sent only to the endpoint you configured. Nothing is proxied through Datanito.

## Performance, honestly

The runtime adds no GPU work of its own — speed comes from reuse and routing: `cache_prompt` KV reuse across turns, an exact-match prompt cache (repeat questions answer in ~0.0s), effort routing that skips reasoning tokens on simple prompts, and a RAM governor (`q8_0` KV cache, flash attention, plan-sized batches). The stack runs across **NVIDIA (CUDA), AMD (ROCm/Vulkan), Intel GPUs, Apple Silicon (Metal), and CPU-only machines** on Linux, macOS, and Windows through `llama.cpp`, Ollama, vLLM, or a remote provider — the governor detects available RAM/VRAM and sizes budgets accordingly. On a 16 GB baseline machine, the bundled 1.5B answers simple turns in ~1s and generates at **~40 tok/s median (measured 37–44 tok/s on this baseline)**; long-form writing and images are slower. The gateway's own overhead with the demo backend (no model) is measured below — reproduce with `python benchmarks/bench.py`:

<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/benchmark.svg" alt="Measured gateway overhead" width="100%"></p>

## How it compares

| | LLM Edge Runtime | Raw llama.cpp server | Cloud chatbots |
| :-- | :-- | :-- | :-- |
| Runs 100% on your hardware | Yes | Yes | No |
| Persistent memory & projects | Built in | No | Platform-dependent |
| Agent file tools with permission prompts | Yes | No | Varies / none |
| Vision (images) | Yes | With projector | Yes |
| Web search built in | Yes | No | Yes |
| Any OpenAI-compatible provider | Yes | No | No |
| Cost after download | $0 | $0 | Subscription / per-token |

## Security & privacy

- **Local by default:** binds to `127.0.0.1`, zero telemetry, and all memory, chats, and tools stay on your disk (`~/.llm-edge-runtime`).
- **Sandboxed agent:** every file path resolves inside a single workspace root; system paths are blocked, file sizes are capped, and there is no delete tool.
- **Ask-first permissions:** mutating operations can require explicit Allow/Deny confirmation in the composer before anything changes.
- **Hardened fetching:** SSRF-guarded web fetch/search (public-IP checks, redirect re-validation, size caps); secrets and PII-shaped text are rejected from memory.
- **Provider keys stay local:** stored with `0600` permissions, masked in API responses, and never logged.
- **EU-ready:** designed for GDPR-aligned local processing (data stays on your infrastructure) and EU AI Act transparency documented in the model card. See [SECURITY.md](https://github.com/miladsaraf/llm-edge-runtime/blob/main/SECURITY.md) for reporting and the full security model.

## Models

- **Datanito-OSS-1 1.5B (ready):** [Hugging Face](https://huggingface.co/datanito/Datanito-OSS-1-1.5B) — IQ4_XS GGUF + vision projector. This is the release to use today; the runtime defaults to it.
- **Any model your backend already serves works too** (`--model <name>`), including remote providers added in Settings. See [docs/DISTRIBUTION-AND-MODEL-CARD.md](docs/DISTRIBUTION-AND-MODEL-CARD.md) for distribution status.

## FAQ

**Do I need a GPU?** No. CUDA, ROCm/Vulkan, Intel GPUs, Apple Silicon Metal, and CPU-only all work through `llama.cpp`; the governor sizes the plan to the machine it finds.

**What hardware and OS do I need?** Linux, macOS, or Windows on any modern laptop or desktop. The bundled 1.5B (`IQ4_XS`, 1.23 GB) fits smaller memory budgets via the Eco governor. Bigger models follow your backend's memory rules (`llama.cpp` partial offload `-ngl` splits layers between GPU and system RAM).

**Can I use GPT-4o, Claude, or a hosted open model?** Yes — add any OpenAI-compatible endpoint in Settings → Model → External providers. Provider-specific features (vision, tools) depend on what that provider supports.

**Is anything sent to the cloud?** Only when you invoke web search/fetch, download a model, or explicitly pick a remote provider. Local inference, memory, and tools never leave the machine.

**Why is it fast for a gateway?** `cache_prompt` KV reuse across turns, an exact-match prompt cache, effort routing (reasoning tokens only when they help), a hard reasoning budget, and `q8_0` KV cache with flash attention — the measured numbers above are from this stack, not the raw engine alone.

**Can my existing tools or agents use it?** Yes — anything that speaks the OpenAI API can point at `http://127.0.0.1:8787/v1`, and Agent mode tools are also offered to API clients that pass `tools` natively.

## Limits

- A 1.5B model is a 1.5B model: long reasoning, very long documents, and exact arithmetic will degrade — the runtime mitigates (routing, retries, grounded search) but cannot repeal scale. Vision is experimental at this size.
- Remote providers are used as-is: quality, latency, cost, and data handling follow that provider's terms.
- No authentication by default; if you bind beyond localhost, set `--api-key` behind a proper reverse proxy.
- The prompt cache returns stored answers for identical prompts; regenerate bypasses it, and answers that must always be fresh should disable the cache.

## Ecosystem / Related Tools

All packages are on PyPI:

| Package | PyPI | Description |
| :-- | :-- | :-- |
| [llm-pii-shield](https://pypi.org/project/llm-pii-shield/) | pip install llm-pii-shield | Zero-dependency PII & secret redaction for LLM prompts |
| [rag-eval-gate](https://pypi.org/project/rag-grounding-gate/) | pip install rag-grounding-gate | CI gate for citation, numeric grounding, and prompt-injection checks |
| [agent-approval](https://pypi.org/project/agent-approval/) | pip install agent-approval | Human-in-the-loop sign-off for agent tool calls, hash-chained audit log |
| [pqc-cbom-scan](https://pypi.org/project/pqc-cbom-scan/) | pip install pqc-cbom-scan | Post-quantum cryptography inventory (CBOM) & NIST IR 8547 readiness |

## By Datanito

Built by [Datanito](https://datanito.com) — applied AI, local models, and agentic workflows. Companion guardrail packages (such as [llm-pii-shield](https://github.com/miladsaraf/llm-pii-shield), RAG grounding checks, and agent oversight) plug into the skills system when installed.

## License

Apache-2.0. Copyright (c) 2026 [Milad Saraf](https://miladsaraf.com), [Datanito](https://datanito.com). See [LICENSE](https://github.com/miladsaraf/llm-edge-runtime/blob/main/LICENSE). The code is Apache-2.0; the LLM Edge Runtime and Datanito names and logo are reserved trademarks (see [NOTICE](https://github.com/miladsaraf/llm-edge-runtime/blob/main/NOTICE)) and may not be reused to brand a derivative work. Questions and security reports: info@miladsaraf.com (see [SECURITY.md](https://github.com/miladsaraf/llm-edge-runtime/blob/main/SECURITY.md)).

*Attribution & roadmap: Datanito-OSS-1 1.5B is a fine-tune of Qwen/Qwen3.5-2B (Apache-2.0); full provenance on its Hugging Face card. Larger sizes are planned for a later release; only the 1.5B is released.*
