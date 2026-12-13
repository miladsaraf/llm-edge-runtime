<p align="center"><img src="assets/banner.svg" alt="LLM Edge Runtime by Datanito" width="100%"></p>

<p align="center">
  <a href="https://github.com/miladsaraf/llm-edge-runtime/actions/workflows/ci.yml"><img src="https://github.com/miladsaraf/llm-edge-runtime/actions/workflows/ci.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-3776ab?style=flat-square" alt="Python">
  <img src="https://img.shields.io/badge/license-Apache--2.0-green?style=flat-square" alt="Apache-2.0">
  <img src="https://img.shields.io/badge/runtime%20dependencies-zero-brightgreen?style=flat-square" alt="Zero runtime dependencies">
  
</p>

<p align="center"><b>LLM Edge Runtime — a small local gateway that gives any Ollama, llama.cpp or vLLM backend an OpenAI-compatible API, a prompt cache, persistent memory and a RAM budget.</b></p>

## What it is

**LLM Edge Runtime**, by [Datanito](https://datanito.com), sits in front of a local model server. It does not run models itself.

| Feature | Detail |
| :-- | :-- |
| OpenAI-compatible API | `/v1/chat/completions` with SSE streaming, over Ollama, llama.cpp or vLLM; binds to `127.0.0.1` by default |
| Prompt cache | SQLite, keyed on the normalised prompt; repeat answers skip the backend |
| RAM governor | Eco, Balanced and Performance budgets (`--max-ram-gb`), OS headroom reserve, `q8_0` KV cache suggestion |
| Memory and skills | Persistent memory injection, custom skills, `@web` page fetch and keyless `@search` web search with SSRF protection |
| Agent mode (opt-in) | Sandboxed file tools (`list_files`, `read_file`, `write_file`, `move_path`, `organize_folder`) executed server-side inside one workspace root (`LLM_EDGE_WORKSPACE`, default your home folder); enable from the composer or with `"agent_mode": true` |
| Interfaces | Terminal UI (`llm-edge tui`) and a small web UI |
| Datanito stack | Detects the Guardrails packages when installed |

<p align="center"><img src="assets/ui.png" alt="LLM Edge Runtime web UI: sidebar, chat composer and starter prompts" width="100%"></p>

<p align="center"><img src="assets/flow.svg" alt="Architecture" width="100%"></p>

## Measured overhead

The numbers below are the gateway's own cost with the built-in `demo` backend (no model). They say nothing about model speed, which depends on your backend and hardware. Run `python benchmarks/bench.py` to reproduce.

<p align="center"><img src="assets/benchmark.svg" alt="Measured overhead" width="100%"></p>

## Install and run

```bash
pip install git+https://github.com/miladsaraf/llm-edge-runtime.git
llm-edge doctor                                   # detect hardware, print the RAM plan
llm-edge up --backend ollama --model llama3.2     # any model your backend already serves
```

```python
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:8787/v1", api_key="local")
print(client.chat.completions.create(model="llama3.2", messages=[{"role": "user", "content": "Hello"}]).choices[0].message.content)
```

Try it without any model: `llm-edge up --backend demo`.

### Vision with llama.cpp

Image attachments need the multimodal projector next to the model. Start the backend with it:

```bash
llama-server -m datanito-oss-1-1.5b-iq4_xs.gguf --mmproj datanito-oss-1-1.5b.mmproj --jinja --port 8080
llm-edge up --backend llamacpp --endpoint http://127.0.0.1:8080 --model datanito-oss-1:1.5b-iq4_xs
```

The projector (`datanito-oss-1-1.5b.mmproj`) is the matching `mmproj-F16.gguf` for the
Qwen3.5-2B base of the 1.5B release. Without `--mmproj` the backend rejects images and
the runtime returns a clear `vision_unavailable` error instead of a raw HTTP 500.

## About Datanito-OSS-1

Datanito-OSS-1 is an open model family. The **1.5B** IQ4_XS release (`datanito-oss-1:1.5b-iq4_xs`,
~1.2 GB GGUF) is the default model here; the GGUF is built and verified on a 16 GB Mac and runs with a
`q8_0` KV cache from the RAM governor. Weights are not uploaded to the Hub yet; they ship from the
[Datanito-OSS-models](https://github.com/miladsaraf/Datanito-OSS-models) artifacts. The larger catalogue
entries (`3b-q4_k_m`, `7b-q4_k_m`) are listed but not released.
See [docs/DISTRIBUTION-AND-MODEL-CARD.md](docs/DISTRIBUTION-AND-MODEL-CARD.md) for the honest status,
[docs/DATANITO-OSS-FINETUNE-GUIDE.md](docs/DATANITO-OSS-FINETUNE-GUIDE.md) for how the family is
trained and slimmed, and [Datanito-OSS-models](https://github.com/miladsaraf/Datanito-OSS-models) for the pipeline.

## Limits

- No authentication by default; if you bind to anything other than localhost, set `--api-key` and put it behind a proper reverse proxy.
- The cache returns stored answers for identical normalised prompts. Do not enable it where answers must always be fresh.
- Not published on PyPI yet; install from GitHub.

## Part of Datanito

<p align="center"><img src="assets/family.png" alt="Datanito AI Guardrails" width="100%"></p>

| Layer | Repository | What it does |
| :-- | :-- | :-- |
| 1 · Privacy | [`llm-pii-shield`](https://github.com/miladsaraf/llm-pii-shield) | Redacts PII and API keys before text leaves your server |
| 2 · Grounding | [`rag-eval-gate`](https://github.com/miladsaraf/rag-eval-gate) | Checks RAG answers for citations, numbers and injected instructions |
| 3 · Oversight | [`agent-approval`](https://github.com/miladsaraf/agent-approval) | Human sign-off for agent tool calls, with a tamper-evident log |
| Companion | [`pqc-cbom-scan`](https://github.com/miladsaraf/pqc-cbom-scan) | Finds quantum-vulnerable cryptography, exports a CBOM |
| Companion | [`llm-edge-runtime`](https://github.com/miladsaraf/llm-edge-runtime) | Local OpenAI-compatible gateway with prompt cache and memory |
| Model | [`Datanito-OSS-models`](https://github.com/miladsaraf/Datanito-OSS-models) | Training and release pipeline for Datanito-OSS-1 (shipped: 1.5B IQ4_XS) |

## License

Apache-2.0. Copyright (c) 2026 [Milad Saraf](https://miladsaraf.com), [Datanito](https://datanito.com). See [LICENSE](LICENSE). The code is Apache-2.0; the LLM Edge Runtime name and logo are reserved trademarks (see [NOTICE](NOTICE)) and may not be reused to brand a derivative work.
Questions and security reports: info@miladsaraf.com (see [SECURITY.md](SECURITY.md)).
