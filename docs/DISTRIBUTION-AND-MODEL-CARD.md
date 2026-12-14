# Distribution status

Honest status of where things are and where they are *planned* to be. Nothing below is claimed to exist unless it says "available".

| Channel | Status |
| :-- | :-- |
| GitHub source (`miladsaraf/llm-edge-runtime`, Apache-2.0) | **prepared locally (committed + tagged), push pending** |
| Install from GitHub: `pip install git+https://github.com/miladsaraf/llm-edge-runtime.git` | works once the repo is public |
| PyPI package `llm-edge-runtime` | planned, not published |
| Datanito-OSS-1 1.5B GGUF | **built and verified locally** (`datanito-oss-1-1.5b-iq4_xs.gguf`, ~1.2 GB, Apache-2.0); Hugging Face repo `datanito/Datanito-OSS-1-1.5B` prepared (card + files), upload pending account auth |
| Ollama tag `datanito-oss-1:1.5b-iq4_xs` | serves the local GGUF; `:3b-q4_k_m` and `:7b-q4_k_m` reserved in config, **not released** |

The runtime works today with any model your backend already serves (`--model <name>`).
The default model is `datanito-oss-1:1.5b-iq4_xs`, whose GGUF is built and verified on a local
16 GB Mac. The 3B and 7B catalogue entries are placeholders for a later release. The training
pipeline lives in [Datanito-OSS-models](https://github.com/miladsaraf/Datanito-OSS-models)
(`configs/family.json` pins the bases and quant recipes).

## Model card (Datanito-OSS-1-1.5B)

- Release: `datanito-oss-1:1.5b-iq4_xs` — Qwen/Qwen3.5-2B (Apache-2.0, pinned revision `15852e8c1636`), IQ4_XS with imatrix, q8_0 KV cache in this runtime
- Family (catalogue only, not released): `3b-q4_k_m` (Qwen3.5-4B) and `7b-q4_k_m` (Qwen3.5-9B), Q4_K_M
- Training data: permissive only (Apache-2.0 / CC-BY-4.0), licence-gated and pinned
- Release gates (models repo `configs/eval.json`): JSON Schema validity >= 0.99, tool-call exact match >= 0.97, zero hallucinated tool names, per-size latency gates
- Measured at smoke scale (q8_0 KV cache): schema validity 0.75, tool-call accuracy 0.31, unknown-tool rate 0.0. The first two are **below** the full-scale gates; treat this release as a text/vision smoke model, not a production tool-caller yet. Full model card: [artifacts/MODEL_CARD.1.5b.md](https://github.com/miladsaraf/Datanito-OSS-models/blob/main/artifacts/MODEL_CARD.1.5b.md).
