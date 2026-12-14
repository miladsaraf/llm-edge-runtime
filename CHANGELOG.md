# Changelog

## Unreleased
- **Performance claim corrected**: README, Hugging Face card, and profile now cite the measured ~40 tok/s median (37–44 tok/s, 16 GB Apple Silicon); the 1.0.0 notes' unverified 40–60 range is superseded.
- **Docs/hygiene**: removed unreferenced legacy `assets/demo.svg` placeholder; documented the branch + pull-request workflow in CONTRIBUTING.
- **Tests**: search-helper and provider edge-case coverage added (see PRs linked from the changelog entries below).

## 1.0.0
- **First stable release**: LLM Edge Runtime graduates from beta to stable.
- **External providers**: add any OpenAI-compatible endpoint (OpenAI, OpenRouter, Groq, Together, LM Studio, LocalAI, company gateways) in Settings → Model; per-request routing keeps local chats local. Keys stored `0600` and masked in API responses.
- **Mobile sidebar**: tapping the backdrop (or Escape) now dismisses the drawer on narrow screens.
- **Grounded search**: keyless search now queries several sources in parallel (Google News RSS, Wikipedia, Bing, DuckDuckGo, Brave), scores every hit against the query, and drops bot-wall/unrelated pages before they reach the model. Injected results carry a strict one-sentence grounding directive, and creative prompts no longer trigger pointless searches.
- **Search UI**: search answers show a `Sources` row with the domains that grounded them.
- **README**: new banner artwork, refreshed screenshot and demo, provider section, corrected links.
- **Core platform**: Local AI workstation with chat, memory, vision, agent tools, web search, and projects.
- **Models**: Datanito-OSS-1 1.5B (IQ4_XS + imatrix, q8_0 KV) as default; 3B/7B planned.
- **Performance**: 40-60 tok/s on Apple Silicon; runs on NVIDIA/AMD/Intel/CPU via llama.cpp.
- **Memory**: Persistent, query-gated, deduplicated, multilingual; answers recall from storage.
- **Agent tools**: File CRUD with ask-first permissions, Finder reveal, background installs.
- **Web search**: @search/@web in composer, auto-search for time-sensitive queries, web_search tool.
- **Vision**: Image upload/analysis via bundled mmproj projector.
- **Agent mode**: @mentions for skills, background installs with progress, permission prompts.
- **Conversation management**: Hash URLs, pinning, edit/resend, bulk delete, project rename/delete.
- **@mentions**: @search, @web, @pii-shield, @rag-eval, @approval, @pqc with silent application.
- **Security**: Local-first, sandboxed agent, SSRF-hardened, GDPR/EU AI Act ready, Apache-2.0.
- **Branding**: Datanito trademarks reserved (NOTICE), Apache-2.0 code.
- **Docs**: Comparison table, demo assets, cross-platform matrix, enterprise security section.
- **Tests**: 50 passing, CI configured.

## 0.12.12
- Final demo video recorded: real typing, Agent file creation, @search, chat switching — all recorded at full speed in 1280×720 WebM + GIF.
- README finalized: comparison table, demo assets embedded, cross-platform hardware matrix, honest performance numbers, enterprise security section.
- All demo/test artifacts cleaned from database. README assets refreshed (ui.png, demo.gif, demo.webm).
- Tests: 48 passing.

## 0.12.11
- Bare markup-tag answers (Instant mode emitting `<code><code>…` or `<code>Paris</code>`) are unwrapped to their text or treated as bad replies and retried; `<markdown>`/`<answer>` wrapper tags are stripped before HTML-to-Markdown conversion.
- Identity-only replies (heading + self-introduction and nothing else) are detected and retried instead of falling back to showing the introduction; genuine identity questions are exempt.
- Fresh README assets: clean main-pane screenshot (no sidebar clutter) and demo.gif walkthrough (open chat -> compose -> answer -> switch chats).
- Tests: 48 passing.

## 0.12.10
- Persona dumps fixed: a hallucinated "# Datanito-Persona-1" heading + self-introduction is now stripped like other identity preambles, and @mention-activated skills carry an explicit "apply silently — never list or announce skills/personas" instruction (a lone <name> tag reply is retried with thinking enabled).
- `llm-edge` is now a real global command: the package installs its console entry point, and install.sh guarantees resolvability (links the user-base script into ~/.local/bin and adds it to PATH in ~/.zshrc when missing). Verified from an unrelated directory.
- Tests: 48 passing.

## 0.12.9
- Chat management: one-click **delete all chats** (trash button in the Chats header, with confirmation), **Select all** in bulk mode, and real project management — rename/delete any project from its row (chats move to Global on delete, nothing is lost).
- Datanito stack, usable from the composer: the + menu gained a "Datanito stack" section (PII Shield, RAG Eval Gate, Agent Approval, PQC CBOM) that inserts the matching `@mention`, and typing `@` opens a type-to-select palette (same keyboard flow as slash commands) for `@search`, `@web` and the stack skills. Mentions activate the corresponding skill for that turn server-side (PII Shield also force-redacts when its module is installed).
- Tests: 47 passing.

## 0.12.8
- Integrations actually work: the Datanito stack cards (llm-pii-shield, rag-eval-gate, agent-approval, pqc-cbom-scan) previously only showed a toast when clicked. Install now runs as a background server-side job (`POST /v1/stack/install`) with a live progress bar and pip log tail in the card; it keeps running even if Settings (or the tab) is closed, and the card flips to Enable/Disable on completion. Enable/Disable now really toggles the corresponding skill via `/v1/stack/toggle`. Detection invalidates import caches so freshly installed packages appear immediately.
- Verified live: llm-pii-shield and rag-eval-gate installed via the new flow (background job to completion), pii-shield enabled.
- Tests: 46 passing.

## 0.12.7
- Long conversations handled better: the model now receives an optimized window (opening exchange anchor + most recent turns, capped at 16 messages) instead of the entire transcript, generic filler/echo assistant turns are filtered out of history so they cannot teach repetition, and consecutive duplicate assistant replies are dropped. This targets the mid-conversation confusion and repetition loops seen in long chats.
- Today's date is injected into every system prompt so recency questions are grounded.
- Markup leaks cleaned: `<answer>...</answer>` wrappers are unwrapped, bare `<answer>`/`<tools>` schema dumps are treated as bad replies and retried, `<markdown>` wrappers are stripped then HTML-to-Markdown conversion applies, and degenerate phrase repetition loops ("AI, AI, AI...") are truncated at the loop point.
- Sidebar polish: bulk-select uses a proper check-square icon, duplicate chat titles get (2)/(3) suffixes, row buttons are slightly larger, and sidebar scrollbars are thin/custom instead of the chunky native bar.
- One-line installer (`install.sh`, curl-pipe ready) and an FAQ section (hardware, privacy, speed, agent/API compatibility) in the README.
- NOTICE now states unregistered-trademark status explicitly. Tests: 46 passing.

## 0.12.6
- Chat answers are Markdown, not raw HTML: replies written as HTML blocks are converted server-side (headings, lists, emphasis, links) before storage/display, and the prompt forbids raw HTML in chat answers unless HTML code/a file was requested. Fenced code blocks are left untouched.
- Reasoning/answer mismatch handled: Turkish deferred questions ("yazabilir miyim?", "ister misin?") and Turkish creation verbs are now detected, so a reasoning trace that understood the task but answered with a permission question gets a corrective retry instead of shipping the deflection.
- Memory-echo replies (`<name>Milad</name>` as the whole answer) are detected and retried with thinking enabled — Instant mode echoes, Deep mode blogs; refusals/filler still retry thinking-off. `<tools>` schema dumps are likewise suppressed, stripped, and retried.
- JSON-shaped answers ({title, content}) are unwrapped into clean titled documents, including truncated JSON salvaged from the content field.
- Self-serve search: clearly time-sensitive questions (latest/current/today/news/weather/prices/scores) automatically get web results injected server-side when no @search context and no agent tools are in play; agents gained a `fetch_webpage` tool so the model can open links itself. Search/fetch failures are passed to the model as explicit notes instead of silent gaps.
- Tests: 45 passing. Verified by replaying both reported chats: Turkish and English blog prompts now return full, correctly formatted posts in Instant and Deep/effort modes.

## 0.12.5
- No more empty-page flash when loading a chat: the empty state starts hidden, a spinner shows in its place during restore, and the saved theme is applied pre-paint by an inline head script (no dark->light flash either). Verified with timed reload screenshots: the restored conversation in the correct theme is the first thing painted.
- Tests: 45 passing.

## 0.12.4
- Reasoning/answer mismatch fixed: when the reasoning trace understood the task but the final answer deflected (e.g. asking "can I write that?" after reasoning it out, in Turkish or English), the reply is now detected and retried thinking-off. Turkish permission questions (yazabilir miyim, ister misin, hazırlayabilir miyim...) count as deferred tasks, and Turkish creation verbs (yaz, oluştur, hazırla) count as file-creation intent.
- Memory-echo leaks caught: a reply that is only a `<name>Milad</name>`-style tag (or a whole `<tools>` schema block) is treated as a bad reply and retried instead of shown; unmatched markup fragments are stripped from visible text.
- Structured replies unwrapped: when the model answers with a raw {"title": ..., "content": ...} JSON document (complete or truncated), it is presented as a clean titled document instead of a JSON blob; JSON-shaped file content is also extracted correctly by the deterministic file fallback.
- Long-form answers no longer truncate at the 1024-token default: non-JSON-schema requests get a 2048-token floor server-side.
- System prompt trimmed (~255 words, same rules) for faster prefill on every turn.
- Verified by replaying both reported chats: Turkish blog prompt now yields a real Turkish blog post; English blog prompt yields a clean markdown post (no tag, no JSON, no schema dump). Tests: 45 passing.

## 0.12.3
- Conversation language lock: an explicit "speak Turkish/English/... from now on" (including Turkish phrasing) is detected from history and pinned in the system prompt, so short messages like "hi"/"ok" no longer flip the conversation language. Very short messages continue the current topic/language instead of resetting the chat.
- Generic-filler answers ("How can I help you today?" in place of a real answer) are now detected for substantive requests and retried thinking-off without the filler in context; the same applies to broadened refusals ("I don't know what you're asking…").
- Repeated sentences are de-duplicated before display/storage, and the server sends a final `content_replace` delta when cleanup changed the streamed text, so the live UI matches the stored reply exactly.
- Prompt handling: latest instruction is the goal, ambiguity resolves to the most reasonable interpretation stated briefly then proceeds.
- Verified by replaying the reported Turkish conversation: language stays Turkish after the instruction, short tokens answer in-context, and writing requests produce Turkish writing attempts instead of English filler. Tests: 45 passing.

## 0.12.2
- Reasoning cost managed: Balanced mode now resolves to thinking only for prompts that benefit (long, causal, code/debug/math); greetings and simple questions skip reasoning entirely (measured 0.8s / 0 reasoning chars). A hard reasoning budget (default 8k chars, Settings -> Performance slider 2k-20k) cuts over to the direct-answer fallback when reasoning rambles with no answer emerging, so Deep mode stays bounded instead of burning the whole token budget thinking.
- Performance settings you can manage in the UI: Settings -> Performance gained a Thinking effort selector (synced both ways with the composer dropdown + meter) and the Reasoning budget slider, alongside the existing governor mode and plan readouts (context, GPU layers, threads, KV cache, batch, flash attention).
- Prompt handling: latest instruction is the goal (earlier turns are context, not text to repeat); ambiguity resolves to the most reasonable interpretation stated briefly, then proceeds instead of stalling.
- Cache bounded at 2000 entries with LRU pruning (was unbounded growth); repeat-question cache hit measured at 0.0s.
- Division tests run live: balanced greeting vs causal question routing, Deep with a 1.2k reasoning cap still answering via fallback, Turkish greeting with Agent on (no search executed), real-search question still searching, cache repeat, agent file creation verified on disk.
- Tests: 44 passing.

## 0.12.1
- Thinking cost fixed: Balanced (auto) effort now resolves to reasoning only when the prompt plausibly benefits (long, analytical, code/debug/math); greetings and simple questions answer directly with no reasoning tokens (measured: greeting 0.8s / 0 reasoning chars vs 10.5s with reasoning on a debugging prompt). Deep still always reasons; Instant never does.
- No more pointless web searches: agent web_search is skipped server-side for greetings/small talk in any language (hi, merhaba, nasılsın, bonjour, ...) with the instruction to answer directly; the tool prompt also restricts search to genuinely current/external questions. Verified: Turkish greeting with Agent on answers immediately in Turkish, while a real "latest Python release" question still searches and cites.
- Multilingual behaviour: the model is instructed to reply in the user's language, and image honesty is explicit — it understands images but cannot generate raster images; visuals are created as SVG/HTML/CSS code files.
- Path handling: model paths like /workspace/<folder> re-anchor to the workspace root (not a literal ~/workspace folder), folder extraction understands "create a folder named X ... inside it", and explicit "containing: ..." text is honored by the deterministic fallback.
- Tests: 43 passing. Division checks run live: balanced greeting/complex timing, Turkish greeting no-search, real search, cache repeat (0.0s hit), agent file creation with on-disk verification.

## 0.12.0
- Large file writes no longer die at the backend: tool turns get a 4096+ token floor (UI agent turns 6144) instead of the truncating 1024 default, context trimming reserves at most 2048 output tokens, and a backend "failed to parse tool call arguments" error triggers one automatic retry at 8192 tokens with instructions to split the write. New `append_file` tool enables chunked writes; the deterministic fallback also splits large content into write+append chunks.
- The HTML last-resort template is now a complete Apple-style landing page (hero, cards, GSAP ScrollTrigger reveals with graceful fallback) instead of a 243-byte skeleton — verified: the exact prompt that used to fail now produces a real 2.3 KB `index.html`.
- Alternate tool-call markup fragments (`<tool_call><function>run_code</function>...`) are stripped from reply text instead of leaking into the chat.
- Composer effort/agent/ask buttons collapse to icon+meter under 640px so nothing clips at narrow widths.
- Tests: 41 passing.

## 0.11.2
- Folder-named-like-a-file bug fixed at the tool layer: create_directory now refuses file-extension paths ("index.html looks like a file — use write_file"), and write_file reports a clear error when the target is an existing folder.
- Web page fetch hardened: browser User-Agent (the old bot-identifying UA got 403s), and a curl fallback with an SSRF re-check of the final redirected URL for sites that block Python clients. Search/fetch failures are now passed to the model as explicit notes so it says the fetch failed instead of inventing page content.
- `@web` accepts bare domains (`@web example.com` → https://example.com) in the composer and chip; `/web <url>` now inserts into the composer like `/search` instead of only opening a display modal.
- Thinking effort became a proper dropdown (anchored above the effort button) with a 3-bar level meter on the button itself; selecting Instant/Balanced/Deep also sets the RAM governor.
- Streaming correctness: the lead buffer now triggers on real sentence ends (not the dot in "(datanito.com)"), so identity sentences can no longer leak into the live UI; broader generic-refusal detection ("I don't know what you're asking…") triggers the corrective retry, which no longer includes the refused reply in its own context (the model was repeating itself).
- About gained a Technology row (Edge Runtime governor · prompt cache · cache_prompt KV reuse · llama.cpp engine). No obfuscation: protection is by Apache-2.0 licensing plus the trademark NOTICE, keeping the code auditable.
- Tests: 40 passing.

## 0.11.1
- Files actually get created now, even when the model only narrates: deferred tasks ("Would you like me to write…?" after you already asked) are detected and corrected, and as a last resort the runtime deterministically writes the requested file itself — using the model's own fenced code block when present, otherwise a minimal valid starter for the requested filename — then answers with the real path. Duplicate identical tool calls within a turn are de-duplicated.
- Agent nudge: asking to create/change files with Agent mode off no longer sends a doomed request — a minimal bar on top of the composer explains Agent mode is needed, with "Enable Agent" (turns it on and sends) or "Not now" (sends anyway; the model then honestly provides content instead of claiming).
- On successful creation the UI automatically reveals the file in Finder and toasts its path, so creations are visible without hunting.
- Tests: 39 passing.

## 0.11.0
- "Show in Finder" fixed: the route had been registered on the DELETE handler by mistake (`Unknown route: POST /v1/files/open`); it now lives on POST and reveals workspace paths in Finder.
- Regenerate actually regenerates: it now bypasses the prompt cache instead of instantly replaying the identical cached answer.
- Task completion: the prompt now requires finishing the requested task in one turn (write the file, don't just create a folder and ask), and unknown facts about the user get one short honest sentence. (Root cause of the `Milad_Datanito` incident: folders were really created by tools, but `index.html` was never written.)
- Permission mode ("ask first" composer toggle): mutating agent tools (create/write/move/organize) pause and show a minimal bar on top of the composer — what will change, with byte counts — and only run after Allow; Deny feeds the model a denial it explains honestly. Read-only tools never prompt. Works in streaming (SSE permission event + blocking callback) and non-streaming API calls (`agent_permission`).
- Tests: 38 passing.

## 0.10.2
- Memory that actually sticks: capture now extracts up to three explicit facts per message (name, preferences, work/occupation, location, tools) from natural phrasing — "actually my name is Milad and I prefer concise answers and I live in Dubai" saves all three, where previously only narrow "remember that ..." forms and only the first fact were kept. Still conservative: questions and task requests capture nothing, and secrets/PII-shaped text is still rejected.
- Pure fact statements get a deterministic acknowledgement ("Nice to meet you, Milad.") instead of a generated greeting that sometimes volunteered the model's own identity; mixed task messages still generate normally.
- "What do you know about me?" now answers from the full stored memory (name + recent facts, not only pinned ones) with correct second-person phrasing.
- Task-type routing in the system prompt: direct answers for questions, finished drafts for writing, runnable code with a one-line run instruction for code, short bullets for lists/plans.
- Tests: 37 passing.

## 0.10.1
- Composer: autofocus on load and after sending/stopping; the stop button now takes the send button's exact place while streaming (and the send arrow returns immediately after); the dictate (mic) button moved to the right side, directly before send/stop.
- Edit your own messages: user messages carry an Edit button that loads the text (and images) back into the composer and truncates the conversation server-side on resend, so the model continues from the edited point with no stale context.
- Web search produces an AI answer, not a results dump: the composer no longer shows result links. Search reliability rebuilt after DuckDuckGo began bot-walling this client (HTTP 202 anomaly): engines are now tried in order — Brave (via curl when available, since Brave rate-limits Python TLS fingerprints), DuckDuckGo Lite/HTML, then Bing — with position-accurate snippet pairing and real URLs reconstructed from Brave's printed citations.
- About gained an explicit License row (Apache-2.0 code; brand/logo trademark reserved per NOTICE).
- Tests: 36 passing.

## 0.10.0
- The attach (+) dropdown now opens anchored directly above the plus button instead of floating in the composer centre.
- Web search, the smart way: the attach menu no longer opens a separate prompt — "Search the web" / "Fetch a web page" insert `@search` / `@web` straight into the composer with a removable mode chip, where you type the query or paste the link inline. Agent tools gained `web_search`, so in Agent mode the model decides itself when fresh information is needed, searches, and cites sources (verified live).
- Created files are visible: tool cards for completed operations carry a "Show in Finder" button (workspace-sandboxed `POST /v1/files/open`), and unverified file claims are now suppressed and corrected in streaming too, even when tools are off.
- Real conversation URLs: the current chat lives in the URL hash (`#/chat/<id>`), survives reloads and sharing, and responds to hash changes (back/forward). Chats can be pinned to a Pinned group at the top of the sidebar (persisted server-side).
- Settings has a fixed height (620px, content scrolls inside) — switching tabs no longer resizes the card.
- Speed: llama.cpp requests now enable `cache_prompt`, so follow-up turns reuse the backend prompt cache instead of reprocessing the whole transcript. Combined with the instant-effort default, the prompt cache, and the governor's q8_0 KV / flash-attention plan, this is the fastest honest configuration for this class of local engine (the runtime is a gateway over llama.cpp; the wins are reuse, defaults, and tuning, not a different engine).
- About now names Quanta and Nito alongside the models/agentic work, and carries the © 2026 Milad Saraf · Datanito AI copyright row; code remains Apache-2.0 with names/logo reserved by NOTICE.
- Tests: 35 passing.

## 0.9.2
- Tool-call honesty: the model can no longer claim it created/wrote/listed files without a tool result. Claims are detected and corrected in one pass (calling the real tool when Agent tools are offered, or plainly providing the content and saying it still needs saving). Tool instructions require reporting exact paths from results and fixing errors instead of stopping.
- Real execution for this model family: Hermes-style `<tool_call>` markup emitted as text (including the `<parameter>Content: ...` variant and `text` parameter alias) is parsed and executed; the round limit was raised to 7 (the model makes one call per round); absolute workspace-intended paths like `/my-folder` are re-anchored inside the sandbox while system locations stay blocked. If tools ran but the reply is empty, a summarizing pass (with a deterministic path summary as fallback) answers instead.
- Tool-call design: collapsible cards with status (running/done/failed), human labels, mono targets, and result summaries ("Folder ready: …", "Wrote 11 bytes to …"); results are annotated server-side and persisted, so cards survive reloads.
- Composer mode chips: active modes derived from the actual prompt/state — Agent mode, Web search (`@search …`), Web page (`@web …`) — shown above the textarea with query/URL context and an × to turn each off. The attach menu inserts tokens that immediately surface as chips.
- Tests: 33 passing.

## 0.9.1
- Root-cause fix for repeated generic refusals ("I don't know how to help you with that."): the prompt cache had stored that refusal per prompt and replayed it instantly. Generic refusals are now never cached or served, poisoned entries are purged at startup, and the cache key hashes the full conversation (previously only the last 6 messages, which collided across chats). The system prompt now forbids refusing benign requests and tells the model to give a first step or ask one clarifying question; a corrective retry (thinking off) runs automatically if a refusal still slips through, and streaming holds the refusal back so it never reaches the UI.
- Long chats: context trimming now uses a realistic ~4 chars/token estimate (the old estimate cut far too early), always keeps the opening exchange as an anchor plus recent turns, marks omissions explicitly, and never trims below a 4096-token window — the main sources of mid-conversation confusion.
- Composer effort control: the thinking button is now Instant / Balanced / Deep and also sets the RAM governor (eco / balanced / performance), so one control shows thinking level and resource allowance together. Default is Instant (thinking off) for the fastest direct answers.
- AI chat titles are plain text only: quoted spans are unwrapped and markdown/quotes/prefixes stripped.
- Tool calls render human-readable and collapsible ("Listed files · agent-test-ws") instead of raw JSON; the sidebar user area gained a hairline top border; Settings → About gained a professional Datanito AI line (models, Quanta, agentic workflows) linking to datanito.com.
- `llm-edge doctor` prints the recommended optimized llama-server command (full GPU offload, flash attention, q8_0 KV cache, plan batch/threads/context).
- Brand protection: added NOTICE reserving the LLM Edge Runtime / Datanito names and logo as trademarks while the code stays Apache-2.0.
- Tests: 28 passing.

## 0.9.0
- Memory, fixed properly: legacy duplicate name rows ("Alex", "Taylor", "Milad" in different scopes) are migrated to one canonical global name at startup; scope/key casing no longer splits facts in two. Explicit self-recall ("what is my name?", "who am i") is answered from storage instead of being generated, so the model can no longer invent a name, and short name statements ("my name is Milad", "I'm Milad") get a deterministic acknowledgement. The profile display name and the remembered name are kept in sync both ways.
- The Settings auto-capture toggle and scope now actually reach the server (`auto_memory` / `auto_memory_scope`); previously capture always ran with the chat's project scope.
- Answer quality: identity sentences are stripped wherever they appear in a reply (not only at the start); the system prompt now requires grounding in the conversation or provided context, forbids invented names/numbers/links, and tells the model to say it doesn't know instead of guessing.
- Vision works end-to-end again: the 1.5B release needs its `mmproj` projector (`--mmproj datanito-oss-1-1.5b.mmproj`) on the llama.cpp command line; when it is missing the runtime returns an actionable `vision_unavailable` error instead of raw HTTP 500. Image answers verified through the web UI.
- Agent mode (opt-in, composer wrench button or `"agent_mode": true`): built-in sandboxed file tools — list, read, write, create folder, move, and organize-by-type (dry run by default) — execute server-side inside `LLM_EDGE_WORKSPACE` (default: home folder), up to three tool rounds per turn. There is no delete tool.
- Chat titles are generated by the model in the background from the first message (created instantly with a fallback title, renamed when ready); markdown markers are stripped from generated titles.
- UI: assistant messages no longer carry an "Assistant" label (the model name moved into the message footer stats); New chat and sidebar search have stronger contrast and borders; the open chat has a visible left bar and bold title; all icons moved to a real SVG sprite (`/static/icons.svg`) referenced with `<use>` — no emoji, no inline icon markup.
- Brand: the supplied LLM Edge Runtime logo is now the product mark everywhere (sidebar, empty state, favicon, app icons, `assets/mark.svg`); it is transparent, theme-aware via `currentColor`, and keeps its orange accent on both themes. Originals kept in `assets/brand/user-logo/`.
- Tests: 26 passing (memory migration/scope/recall, identity stripping, agent-tool sandboxing).


## 0.8.1
- Chat continuity is guaranteed server-side: when a client sends only the newest turn for an existing `chat_id`, the transcript is rebuilt from storage (`hydrate_messages`) instead of starting cold. Client also re-hydrates an open chat after a reload or a failed list fetch.
- Chat quality: the stock "I'm Datanito-OSS-1…" self-introduction is stripped from ordinary answers, including the streamed prefix (identity questions keep it). System prompt tells the model to continue the conversation and never re-greet.
- Web search, no API key: `@search <query>` (UI, `/search`, TUI) runs a DuckDuckGo Lite search through the SSRF-guarded fetcher and injects ranked titles, snippets and URLs; `GET|POST /v1/web/search`. `@web` now works on interpreters without a system CA store by verifying against `certifi`.
- UI: attach menu is a one-tap list (Upload files, Search the web, Fetch a web page); the user dropdown fits the sidebar and carries the hardware summary that used to sit in the sidebar; project rows open their newest chat on tap; shortcut chips render ⌘/⇧/⌥ on macOS; sidebar collapse now reclaims layout width instead of translating over the content.
- Settings: the model manager only shows the actually served model as installed (no more false "installed" for catalogue presets), lists have a stable height, and the card no longer resizes when switching tabs.
- Storage: abandoned empty "New Chat" placeholders are pruned at startup; new chats fall back to a title derived from the first message instead of always "New Chat".
- Memory injection is now query-gated: only facts that match the newest user turn (plus pinned ones) reach the system prompt, de-duplicated per key, so an unrelated question is no longer answered with the user's name and preferences.
- Fetched pages and search results travel as reference context instead of being pasted into the user's bubble, and the sources card clears itself once the answer lands.
- Tests: 20 passing (hydration, identity-preamble stripping, empty-chat pruning, memory gating).

## 0.8.0
- Rebrand to **LLM Edge Runtime, by Datanito**: new stacked-server mark, grayscale-only palette, Geist typography, and a minimal ChatGPT-style web UI (sidebar, header, composer).
- Web UI rebuilt from scratch: single token block per theme, WCAG AA contrast in dark and light, zero gradients, no duplicate IDs. Settings now holds Profile, General, Model, Memory, Performance, Integrations and About.
- Memory and Stack are managed in Settings; the standalone memory drawer is gone. `/forget` and `/mem` open Settings → Memory.
- Model identifies as Datanito-OSS-1 by Datanito AI; the empty state shows the served model tag. 1.5B IQ4_XS is the default; 3B/7B are catalogue-only.
- Brand assets and docs rewritten (banner, flow, benchmark, demo, `ui.png`) in the flat grayscale system.
- Repository links point at `miladsaraf/*`.

## 0.7.0
- Datanito-OSS-1 family wiring: default model is now the ultra-light lead release `datanito-oss-1:1.5b-iq4_xs` (CLI, TUI, demo backend health, examples).
- Model catalogue now lists the family: `1.5b-iq4_xs` (ultra-light, fits eco RAM budgets), `3b-q4_k_m`, `7b-q4_k_m`; the old `2b-*` placeholders are removed. q8_0 KV cache remains the plan default.
- Docs updated: distribution/model-card status and the fine-tuning guide reference `configs/family.json` and the release eval gates in Datanito-OSS-models. Still no weights released; placeholders only.

## 0.5.0
- Consistent model naming: the planned model is Datanito-OSS-1-2B (tags `datanito-oss-1:2b-*`). No weights are released.
- Replaced unmeasured comparison graphic with measured gateway overhead and a reproducible `benchmarks/bench.py`.
- Distribution document now states what is available and what is only planned.
- Install hints for the Datanito packages point at GitHub.
