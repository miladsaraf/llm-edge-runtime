<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/banner.jpg" alt="LLM Edge Runtime von Datanito — private lokale KI-Workstation" width="100%"></p>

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

<p align="center"><a href="https://github.com/miladsaraf/llm-edge-runtime/blob/main/README.md">English</a> | <b>Deutsch</b></p>

<p align="center"><b>Ihr eigenes KI-Labor — auf Ihrem eigenen Rechner.</b><br>
Eine private lokale KI-Workstation von <a href="https://datanito.com">Datanito</a> — chatten mit persistentem Gedächtnis, Bilder prüfen, im Web suchen, berechtigungsgesteuerte Datei-Tools ausführen und beliebige OpenAI-kompatible Modelle einbinden. Nichts verlässt Ihren Computer, außer auf Ihren Wunsch. Entwickelt für den Einsatz in der EU, den USA und international.</p>

<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/demo.gif" alt="LLM Edge Runtime Demo: lokaler Chat, Agent-Dateierstellung, geerdete Websuche und Theme-Wechsel" width="100%"></p>

<details>
<summary>UI-Vorschau &amp; WebM-Demo</summary>

<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/ui.png" alt="LLM Edge Runtime Web-UI: Sidebar, Chat-Composer und Starter-Prompts" width="100%"></p>

<p align="center"><a href="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/demo.webm">Demo ansehen (WebM)</a></p>

</details>

## Was es tut

LLM Edge Runtime sitzt vor Ihrem Modellserver — `llama.cpp`, Ollama, vLLM oder einem beliebigen OpenAI-kompatiblen Anbieter — und macht daraus eine vollständige, plattformübergreifende Workstation:

| Fähigkeit | Details |
| :-- | :-- |
| **Chat-Workstation** | Hash-verlinkbare Konversationen (`#/chat/<id>`), Anheften, Bearbeiten-und-erneut-senden, Regenerieren, Projekte, Hell-/Dunkel-Designs, vollständige Tastaturkürzel |
| **Jedes Modell, lokal oder remote** | Betreiben Sie das mitgelieferte 1.5B-Modell lokal oder fügen Sie OpenAI, OpenRouter, Groq, Together, LM Studio, LocalAI oder ein Unternehmens-Gateway unter Settings → Model → External providers hinzu. Das Modellmenü leitet jede Anfrage an den richtigen Endpunkt |
| **Gedächtnis, das haftet** | Erfasst Name, Präferenzen, Arbeit und Standort aus natürlichen Sätzen, dedupliziert Einträge, gated Kontext per Abfrage in Prompts und beantwortet Recall-Fragen strikt aus dem Speicher |
| **Vision** | Bilder anhängen und lokal Fragen stellen (erfordert den Modellprojektor; siehe Schnellstart) |
| **Sandboxed Agent-Tools** | Dateien innerhalb eines einzigen Workspace-Roots erstellen, schreiben, anhängen, verschieben, auflisten und lesen — mit beobachtbaren Tool-Karten, Datei-Manager-Reveal und optionalem **Ask-first-Berechtigungsmodus** |
| **Websuche in Eigenregie** | `@search` und `@web` im Composer (reine Domains werden unterstützt), Auto-Suche für zeitkritische Fragen und ein `web_search`-Tool im Agent-Modus |
| **Effort- & RAM-Governor** | Instant / Balanced / Deep Thinking gepaart mit Eco- / Balanced- / Performance-Ressourcenmodi — überspringt Reasoning-Tokens bei einfachen Turns und begrenzt ausuferndes Denken |
| **Drop-in-OpenAI-API** | `/v1/chat/completions` mit SSE-Streaming, Prompt-Cache, null Laufzeitabhängigkeiten und `127.0.0.1`-Bindung als Standard |
| **Guardrails-Stack-ready** | Erkennt die Datanito-Pakete für Datenschutz, RAG-Erdung und Agent-Aufsicht, wenn sie installiert sind |

<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/flow.svg" alt="Architektur: Oberflächen, Runtime-Kern, Agent-Tools, Backends" width="100%"></p>

## Schnellstart

**1. Modell beschaffen** — [Datanito-OSS-1-1.5B auf Hugging Face](https://huggingface.co/datanito/Datanito-OSS-1-1.5B): die GGUF (1,23 GB) und ihr Vision-Projektor (668 MB).

**2. Backend starten** (`llama.cpp` dargestellt; Ollama und vLLM funktionieren ebenfalls):

```bash
llama-server -m datanito-oss-1-1.5b-iq4_xs.gguf --mmproj datanito-oss-1-1.5b.mmproj \
  --jinja --reasoning-format deepseek -c 8192 -ngl 999 -fa on -ctk q8_0 -ctv q8_0 --port 8080
```

**3. Runtime installieren und starten:**

```bash
curl -fsSL https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/install.sh | sh
# …or manually:
pip install llm-edge-runtime
llm-edge doctor   # hardware, RAM plan, recommended backend command
llm-edge up --backend llamacpp --endpoint http://127.0.0.1:8080 --model datanito-oss-1:1.5b-iq4_xs
```

Öffnen Sie **http://127.0.0.1:8787** — der Composer erhält automatisch den Fokus; drücken Sie die Schraubenschlüssel-Schaltfläche, um den Agent-Modus zu aktivieren, wenn Dateien erstellt werden sollen.

Probieren Sie es ohne Modell mit `llm-edge up --backend demo` aus, oder zeigen Sie einen bestehenden OpenAI-SDK-Client auf `http://127.0.0.1:8787/v1`:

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

## Eigenen Modellanbieter mitbringen

Die Runtime ist nicht an Datanito-Modelle gebunden. Fügen Sie jeden Endpunkt hinzu, der die OpenAI-API spricht:

**In der UI** — Settings → Model → *External providers*: Name, Base-URL, Modell-ID, optionaler API-Key → **Add provider**. Er erscheint im Modellmenü; die Auswahl leitet die Anfragen dieser Konversation an den Anbieter, während der Rest der App lokal weiterarbeitet.

**Über die CLI:**

```bash
# OpenAI
llm-edge up --backend openai --endpoint https://api.openai.com --model gpt-4o-mini

# A local LM Studio / LocalAI / vLLM server
llm-edge up --backend openai --endpoint http://127.0.0.1:1234 --model local-model
```

Schlüssel werden ausschließlich in `~/.llm-edge-runtime/providers.json` (Modus `0600`) gespeichert, in jeder API-Antwort maskiert und nur an den von Ihnen konfigurierten Endpunkt gesendet. Nichts wird über Datanito proxiert.

## Leistung — ehrlich betrachtet

Die Runtime fügt selbst keine GPU-Arbeit hinzu — Geschwindigkeit entsteht durch Wiederverwendung und Routing: `cache_prompt`-KV-Reuse über Turns hinweg, ein Exact-Match-Prompt-Cache (Wiederholungsfragen antworten in ~0,0 s), Effort-Routing, das Reasoning-Tokens bei einfachen Prompts überspringt, und ein RAM-Governor (`q8_0`-KV-Cache, Flash Attention, plan-dimensionierte Batches). Der Stack läuft auf **NVIDIA (CUDA), AMD (ROCm/Vulkan), Intel-GPUs, Apple Silicon (Metal) und CPU-only-Maschinen** unter Linux, macOS und Windows — über `llama.cpp`, Ollama, vLLM oder einen Remote-Anbieter; der Governor erkennt verfügbaren RAM/VRAM und dimensioniert Budgets entsprechend. Auf einer 16-GB-Basismaschine beantwortet das mitgelieferte 1.5B einfache Turns in ~1 s und generiert mit **~40 tok/s Median (gemessen 37–44 tok/s auf dieser Baseline)**; Langform-Schreiben und Bilder sind langsamer. Der eigene Overhead des Gateways mit dem Demo-Backend (kein Modell) ist unten gemessen — reproduzierbar mit `python benchmarks/bench.py`:

<p align="center"><img src="https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/assets/benchmark.svg" alt="Gemessener Gateway-Overhead" width="100%"></p>

## Vergleich

| | LLM Edge Runtime | Roher llama.cpp-Server | Cloud-Chatbots |
| :-- | :-- | :-- | :-- |
| Läuft zu 100 % auf Ihrer Hardware | Ja | Ja | Nein |
| Persistentes Gedächtnis & Projekte | Eingebaut | Nein | Plattformabhängig |
| Agent-Dateitools mit Berechtigungsabfragen | Ja | Nein | Variiert / keine |
| Vision (Bilder) | Ja | Mit Projektor | Ja |
| Eingebaute Websuche | Ja | Nein | Ja |
| Jeder OpenAI-kompatible Anbieter | Ja | Nein | Nein |
| Kosten nach dem Download | $0 | $0 | Abo / pro Token |

## Sicherheit & Datenschutz

- **Lokal als Standard:** Bindung an `127.0.0.1`, null Telemetrie, und sämtliches Gedächtnis, alle Chats und Tools bleiben auf Ihrer Platte (`~/.llm-edge-runtime`).
- **Sandboxed Agent:** Jeder Dateipfad wird innerhalb eines einzigen Workspace-Roots aufgelöst; Systempfade werden blockiert, Dateigrößen sind begrenzt, und es gibt kein Delete-Tool.
- **Ask-first-Berechtigungen:** Mutierende Operationen können eine explizite Allow/Deny-Bestätigung im Composer verlangen, bevor sich etwas ändert.
- **Gehärtetes Fetching:** SSRF-geschütztes Web-Fetch/-Search (Public-IP-Prüfungen, Redirect-Revalidierung, Größenlimits); Secrets und PII-förmiger Text werden aus dem Gedächtnis abgelehnt.
- **Provider-Schlüssel bleiben lokal:** gespeichert mit `0600`-Rechten, in API-Antworten maskiert und niemals geloggt.
- **EU-ready:** ausgelegt auf DSGVO-konforme lokale Verarbeitung (Daten bleiben auf Ihrer Infrastruktur) und im Modellcard dokumentierte EU-AI-Act-Transparenz. Siehe [SECURITY.md](https://github.com/miladsaraf/llm-edge-runtime/blob/main/SECURITY.md) für Meldungen und das vollständige Sicherheitsmodell.

## Modelle

- **Datanito-OSS-1 1.5B (bereit):** [Hugging Face](https://huggingface.co/datanito/Datanito-OSS-1-1.5B) — IQ4_XS GGUF + Vision-Projektor. Das ist die heute zu verwendende Version; die Runtime nutzt sie als Standard.
- **Jedes Modell, das Ihr Backend bereits serviert, funktioniert ebenfalls** (`--model <name>`), einschließlich in den Settings hinzugefügter Remote-Anbieter. Siehe [docs/DISTRIBUTION-AND-MODEL-CARD.md](docs/DISTRIBUTION-AND-MODEL-CARD.md) zum Distributionsstatus.

## Häufige Fragen (FAQ)

**Brauche ich eine GPU?** Nein. CUDA, ROCm/Vulkan, Intel-GPUs, Apple Silicon Metal und CPU-only funktionieren alle über `llama.cpp`; der Governor dimensioniert den Plan auf die gefundene Maschine.

**Welche Hardware und welches OS brauche ich?** Linux, macOS oder Windows auf jedem modernen Laptop oder Desktop. Das mitgelieferte 1.5B (`IQ4_XS`, 1,23 GB) passt sich über den Eco-Governor an kleinere Speicherbudgets an. Größere Modelle folgen den Speicherregeln Ihres Backends (`llama.cpp`-Partial-Offload `-ngl` teilt Layer zwischen GPU und System-RAM).

**Kann ich GPT-4o, Claude oder ein gehostetes offenes Modell verwenden?** Ja — fügen Sie jeden OpenAI-kompatiblen Endpunkt in Settings → Model → External providers hinzu. Provider-spezifische Funktionen (Vision, Tools) hängen davon ab, was der jeweilige Anbieter unterstützt.

**Wird irgendetwas in die Cloud gesendet?** Nur, wenn Sie Websuche/-fetch aufrufen, ein Modell herunterladen oder ausdrücklich einen Remote-Anbieter wählen. Lokale Inferenz, Gedächtnis und Tools verlassen die Maschine niemals.

**Warum ist es für ein Gateway schnell?** `cache_prompt`-KV-Reuse über Turns, ein Exact-Match-Prompt-Cache, Effort-Routing (Reasoning-Tokens nur, wenn sie helfen), ein hartes Reasoning-Budget und `q8_0`-KV-Cache mit Flash Attention — die gemessenen Zahlen oben stammen von diesem Stack, nicht von der Roh-Engine allein.

**Können meine vorhandenen Tools oder Agenten es nutzen?** Ja — alles, was die OpenAI-API spricht, kann auf `http://127.0.0.1:8787/v1` zeigen, und Agent-Modus-Tools werden API-Clients, die `tools` nativ übergeben, ebenfalls angeboten.

## Einschränkungen

- Ein 1.5B-Modell bleibt ein 1.5B-Modell: lange Schlussfolgerungen, sehr lange Dokumente und exakte Arithmetik werden degradieren — die Runtime mildert ab (Routing, Retries, geerdete Suche), kann Skalierung aber nicht aufheben. Vision ist in dieser Größe experimentell.
- Remote-Anbieter werden wie besehen verwendet: Qualität, Latenz, Kosten und Datenhandhabung folgen den Bedingungen des jeweiligen Anbieters.
- Standardmäßig keine Authentifizierung; wenn Sie über Localhost hinaus binden, setzen Sie `--api-key` hinter einen ordnungsgemäßen Reverse Proxy.
- Der Prompt-Cache gibt gespeicherte Antworten für identische Prompts zurück; Regenerate umgeht ihn, und Antworten, die immer frisch sein müssen, sollten den Cache deaktivieren.

## Ökosystem / Verwandte Tools

Alle Pakete sind auf PyPI:

| Paket | PyPI | Beschreibung |
| :-- | :-- | :-- |
| [llm-pii-shield](https://pypi.org/project/llm-pii-shield/) | pip install llm-pii-shield | Zero-dependency PII & secret redaction for LLM prompts |
| [rag-eval-gate](https://pypi.org/project/rag-grounding-gate/) | pip install rag-grounding-gate | CI gate for citation, numeric grounding, and prompt-injection checks |
| [agent-approval](https://pypi.org/project/agent-approval/) | pip install agent-approval | Human-in-the-loop sign-off for agent tool calls, hash-chained audit log |
| [pqc-cbom-scan](https://pypi.org/project/pqc-cbom-scan/) | pip install pqc-cbom-scan | Post-quantum cryptography inventory (CBOM) & NIST IR 8547 readiness |

## Von Datanito

Gebaut von [Datanito](https://datanito.com) — Applied AI, lokale Modelle und agentische Workflows. Begleitende Guardrail-Pakete (wie [llm-pii-shield](https://github.com/miladsaraf/llm-pii-shield), RAG-Erdungsprüfungen und Agent-Aufsicht) docken an das Skills-System an, wenn sie installiert sind.

## Lizenz

Apache-2.0. Copyright (c) 2026 [Milad Saraf](https://miladsaraf.com), [Datanito](https://datanito.com). Siehe [LICENSE](https://github.com/miladsaraf/llm-edge-runtime/blob/main/LICENSE). Der Code steht unter Apache-2.0; die Namen und Logos von LLM Edge Runtime und Datanito sind reservierte Marken (siehe [NOTICE](NOTICE)) und dürfen nicht zur Kennzeichnung eines Derivats verwendet werden. Fragen und Sicherheitsmeldungen: info@miladsaraf.com (siehe [SECURITY.md](https://github.com/miladsaraf/llm-edge-runtime/blob/main/SECURITY.md)).

*Attribution & Roadmap: Datanito-OSS-1 1.5B ist ein Fine-Tune von Qwen/Qwen3.5-2B (Apache-2.0); vollständige Herkunft auf seiner Hugging-Face-Karte. Größere Varianten sind für eine spätere Veröffentlichung geplant; veröffentlicht ist nur die 1.5B-Version.*
