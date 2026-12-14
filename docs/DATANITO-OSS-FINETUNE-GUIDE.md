# Datanito-OSS-1 Fine-Tuning & Slimming Guide

The released weights and their model card live at [datanito/Datanito-OSS-1-1.5B](https://huggingface.co/datanito/Datanito-OSS-1-1.5B);
this runtime serves the result. Lead release: **Datanito-OSS-1-1.5B** (`datanito-oss-1:1.5b-iq4_xs`).

1. **Family & pins:** `configs/family.json` pins the bases — 1.5b on `Qwen/Qwen3.5-2B`, 3b on `Qwen/Qwen3.5-4B`, 7b on `Qwen/Qwen3.5-9B` (all Apache-2.0, vision-capable). The 1.5b release quantizes to **IQ4_XS with imatrix**; 3b/7b to **Q4_K_M**. All releases run with **q8_0 KV cache** here (`build_runtime_plan` sets `kv_cache_type="q8_0"`).
2. **Cross-Platform Training:** NVIDIA CUDA (`4-bit NF4 QLoRA`, `r=32`, `lora_alpha=64`, `lr=1.5e-4`, `packing=True`, completion-only loss, cosine schedule, seed 3407, bf16 merge) and Apple Silicon (`mlx_vlm` LoRA + dequantized export).
3. **Alignment Focus:** Strict `response_format` JSON Schema, deterministic MCP tool calling with zero hallucinated arguments, compact `<think>` traces (<200 tokens), factual calibration across T=0.15-0.35, stability sweep T=0.0-2.0.
4. **Permissive data only:** `nvidia/Nemotron-SFT-SWE-v3` (CC-BY-4.0), `NousResearch/hermes-function-calling-v1` (Apache-2.0), `txchmechanicus/qwen3.5-toolcalling-v2` (Apache-2.0) — all pinned, deduplicated, and licence-gated in `Datanito-OSS-models`.
5. **Imatrix Slimming:** calibrate the F16 GGUF with `llama-imatrix` (150 chunks x <=1024 tokens) before quantizing to IQ4_XS (1.5b) or Q4_K_M (3b/7b) at the pinned llama.cpp revision.
6. **Release gates before any publish:** `datanito-oss evaluate` / `datanito-oss bench` against this runtime's `/v1` endpoint — JSON Schema validity >= 0.99, tool-call exact match >= 0.97, zero unknown tools, per-size TTFT/tok-s gates (`configs/eval.json` in the models repo).

## Serve it here

```bash
llm-edge up --backend llamacpp --model datanito-oss-1:1.5b-iq4_xs --endpoint http://127.0.0.1:8080 --mode balanced
# or via Ollama: llm-edge up --backend ollama --model datanito-oss-1:1.5b-iq4_xs
```
