# Launch kit — LLM Edge Runtime + Datanito-OSS-1

Everything needed to publish tomorrow, in order. Nothing here requires new code.

---

## 1. GitHub: `miladsaraf/llm-edge-runtime` (the runtime)

**Status: published.** The repo is public, `main` is pushed, tag `v1.0.0` exists, and the GitHub Release is live at
<https://github.com/miladsaraf/llm-edge-runtime/releases/tag/v1.0.0>. CI is green on Python 3.9/3.11/3.13.

Done:
1. Public repo **`miladsaraf/llm-edge-runtime`** (no auto-init; our README and LICENSE are the source of truth).
2. `git push -u origin main` plus the `v1.0.0` tag.
3. **Release `v1.0.0`** with the CHANGELOG 1.0.0 notes (external providers, rebuilt grounded search, mobile sidebar fix, fresh assets).
4. Description and topics (`llm`, `local-ai`, `llamacpp`, `gguf`, `privacy`, `agent`, `datanito`, `openai-api`) set.
5. Repo is linked from the Hugging Face model card.

Verify after any future push: `banner.jpg`, `demo.gif`, `demo.webm`, `ui.png`, `flow.svg`, `benchmark.svg` all return 200 from `raw.githubusercontent.com`.

**Why GitHub for the runtime:** code, issues, releases, and discoverability for developers happen there. It's the front door.

## 2. Hugging Face: `datanito/Datanito-OSS-1-1.5B` (the model)

Yes — Hugging Face is the right home for the model: it's where GGUF users, llama.cpp/Ollama users, and model browsers already are, and the card format (files, license, base-model lineage, tags) is built for exactly this.

1. `hf auth login` (your token — only you can do this step).
2. Create the repo (model, public): `datanito/Datanito-OSS-1-1.5B`.
3. Upload from `Datanito-OSS-models/artifacts`:
   ```bash
   hf upload datanito/Datanito-OSS-1-1.5B \
     artifacts/datanito-oss-1-1.5b-iq4_xs.gguf \
     artifacts/datanito-oss-1-1.5b.mmproj \
     --repo-type model
   hf upload datanito/Datanito-OSS-1-1.5B hf/README.md README.md --repo-type model
   ```
   (Card is prepared at `../Datanito-OSS-models/hf/README.md` in the models workspace.)
4. Verify on the hub page: files listed, license Apache-2.0, quick-start snippet renders. Optional: also publish an Ollama-library listing pointing at the GGUF later.

**Why HF for the model, GitHub for the runtime:** each artifact lives where its users already download that kind of thing, and the two pages cross-link (runtime README → model; model card → runtime repo).

## 3. Marketing system (ORB, adapted)

**Owned (you control it — build here first):**
- **datanito.com** — one product section/paragraph for LLM Edge Runtime linking GitHub + HF. This is the asset that compounds; every other channel points here or to the repos.
- **GitHub + HF profiles** — polished READMEs (done), pinned repos, consistent logo/tagline everywhere: *"LLM Edge Runtime, by Datanito — private local AI that does things: writes files, searches, sees images."*

**Rented (visibility, in this order):**
1. **YouTube** — the launch video (script below). Title: *"Your Own AI Lab: LLM Edge Runtime by Datanito (100% Local)"*.
2. **Hacker News** — "Show HN: LLM Edge Runtime – a private local AI workstation (1.5B, vision, agent tools)". Post when you can answer comments for 2–3 hours.
3. **Reddit r/LocalLLaMA** — honest build post with tok/s numbers, RAM use, files created live. This audience rewards transparency (say it's 1.5B, IQ4_XS, experimental vision).
4. **X / LinkedIn** — 30–45s clip cut from the video + one concrete claim ("created a full website on my laptop, offline, permission-gated").

**Borrowed (other people's audiences):**
- local-LLM newsletters/podcasts (pitch the "private agent workstation" angle, offer a live demo)
- Product Hunt (one launch day, team ready to reply all day)
- Awesome-list submissions: `awesome-llm`, local-ai lists, MCP/agent lists (tools story fits)

**Release timing (Germany/EU audience, Monday 14 Dec 2026):** GitHub push **11:30 CET** (done; repo + v1.0.0 Release live, HF model already public so links resolve) → X/LinkedIn teaser **12:00 CET** → **HN Show 16:00 CET** (09:00 PT overlap) → **r/LocalLLaMA 19:00 CET** (EU evening + US afternoon) → Product Hunt Tue (US morning) if used. Reply to everything in week one; ship a fast follow-up release from feedback. Momentum beats a single spike.

**Messaging pillars (rotate, don't dump all at once):**
1. *Private by architecture* — everything local, memory on your disk.
2. *It does things* — files, folders, web search/fetch, images — with ask-first permissions.
3. *Fast because it's honest* — 1.5B IQ4_XS, cache_prompt KV reuse, effort routing (instant/balanced/deep).
4. *By Datanito* — applied AI, models + Quanta/Nito + agentic workflows at datanito.com (mentioned, not hard-sold).

## 4. The video (60–90 seconds)

**Format:** screen recording of the real UI (no fake mockups) + your voiceover. Record at 1440×900, zoom to 125%. Tools: macOS Screen Record / OBS; edit in CapCut or DaVinci Resolve (free). Captions burned in — most people watch muted.

| Time | Shot | Script line |
|---|---|---|
| 0–4s | Logo + tagline card | "This is an AI that lives on my machine — and actually does things." |
| 4–12s | Architecture diagram (assets/flow.svg) | "LLM Edge Runtime, by Datanito. A local gateway: prompt cache, persistent memory, a hardware governor, and your model — llama.cpp behind it all." |
| 12–25s | Chat: "my name is Milad and I prefer…" → ask "what do you know about me?" | "It remembers — privately, on this disk. Ask it later, in any language, and it answers from memory, not guesses." |
| 25–40s | Attach an image, ask about it | "It sees images too — vision projector loaded locally." |
| 40–55s | Agent + Ask-first: "create an index.html…" → Allow → Finder pops the file open | "And with permission prompts, it creates real files — you approve every change, on top of the composer." |
| 55–70s | `@search What is the capital of Australia?` → "Canberra" + Sources row | "Web search when it needs the world — and it knows when it doesn't." |
| 70–85s | Settings → Performance + About | "You control the effort and the machine budget. Apache-2.0 code, trademark-protected brand. By Datanito." |
| 85–90s | End card: GitHub + HF handles | "Links below. Star, download the model, hack on it." |

**Thumbnail:** dark background, your logo, text: "YOUR OWN AI LAB" + small "100% LOCAL". **Description first lines:** what it is, GitHub link, HF model link, timestamps.

## 5. Launch-day checklist

- [x] GitHub repo public + Release v1.0.0 + topics/description set (CI green)
- [ ] HF model repo public with card + both files (gguf + mmproj) verified
- [ ] datanito.com mentions the runtime (one paragraph + links)
- [ ] Video uploaded (YouTube), clip cut for X/LinkedIn
- [ ] HN Show post scheduled with reply coverage
- [ ] r/LocalLLaMA post with honest numbers
- [x] README demo GIF/screenshot current — demo shows local chat, agent file creation, and a grounded `@search` answer
- [ ] Watch issues/comments for 48h; ship fast fixes, changelog them

## 5b. Hugging Face profile optimization (`datanito`)

Checked live: the account exists (avatar, datanito.com + X + GitHub + LinkedIn linked)
but has **0 public models**, no bio interests, and one private bucket (`Quanta-V3`, untouched).
Before publishing the model:

1. **Bio** (Settings → Profile): one line —
   "Applied AI by Datanito — private local models & agents. LLM Edge Runtime:"
   + link `https://github.com/miladsaraf/llm-edge-runtime`.
2. **Interests/tags:** `llm`, `local-ai`, `gguf`, `llama.cpp`, `agents`, `privacy`.
3. **Avatar:** keep the current one if it's the logo; otherwise upload `assets/brand/user-logo/`
   mark on transparent (crops well in a circle).
4. **Publish the model** (section 2) — it becomes the profile's flagship; the card's
   frontmatter tags (`datanito, qwen3.5, gguf, tool-calling, vision, local-llm, edge`)
   drive search/discovery. Double-check license renders as **Apache-2.0** and base-model
   lineage shows Qwen/Qwen3.5-2B.
5. **Phase 2 (after launch week):** a public **Space** running the demo backend
   (`llm-edge up --backend demo`) so visitors can click through the UI in-browser;
   pinned collection "Datanito — Local AI" with the model. Don't let the Space
   imply the demo backend is the real model.
6. Keep the `Quanta-V3` bucket private — nothing about it belongs in launch marketing
   until Quanta itself is announced.

## 5c. Enterprise / privacy positioning (the "big company" layer)

The launch story that scales — for organizations, privacy teams, and security reviewers:

- **Your data never leaves the building.** Inference, memory, files and search context
  stay on the operator's machine; telemetry is off by default. This is the headline
  for any org evaluating AI adoption under GDPR/EU AI Act pressure.
- **Auditable by construction:** Apache-2.0 source (CI-tested), model card with data
  provenance + licence gates, EU AI Act Art. 50-style transparency in the card,
  `SECURITY.md` reporting path, SSRF-hardened fetching, secrets/PII filtering in memory.
- **Human-in-the-loop agenting:** ask-first permission prompts for every file change;
  sandboxed workspace tools with no delete capability; full tool-call cards persisted.
- **Deployment story:** single-node, Apple Silicon / CUDA / CPU; OpenAI-compatible API
  in front of llama.cpp/Ollama/vLLM; RAM governor with eco/balanced/performance budgets
  so IT can predict footprint. Honest limits stated up front (1.5B class, vision experimental).
- One-line enterprise pitch: *"Datanito puts capable AI on your own hardware — private by
  architecture, permissive by licence, boring in the best way for security reviews."*

## 6. What *not* to do

- Don't overclaim benchmarks (no "beats GPT" — this audience checks). Publish measured tok/s and be explicit about 1.5B/IQ4_XS limits.
- Don't obfuscate the code — open source + trademark NOTICE is the protection model; auditable code is a selling point with this audience.
- Don't launch everything the same hour; stagger over the week above.
