<p align="center"><img src="assets/banner.jpg" alt="LLM Edge Runtime von Datanito — private lokale KI-Workstation" width="100%"></p>

<p align="center">
  <a href="https://github.com/miladsaraf/llm-edge-runtime/actions/workflows/ci.yml"><img src="https://github.com/miladsaraf/llm-edge-runtime/actions/workflows/ci.yml/badge.svg" alt="Tests"></a>
  <img src="https://img.shields.io/badge/Version-1.0.0-2563eb?style=flat-square" alt="Version">
  <img src="https://img.shields.io/badge/python-3.9%2B-3776ab?style=flat-square" alt="Python">
  <img src="https://img.shields.io/badge/Lizenz-Apache--2.0-green?style=flat-square" alt="Apache-2.0">
  <img src="https://img.shields.io/badge/Laufzeit-Abhängigkeiten-null-brightgreen?style=flat-square" alt="Null Laufzeit-Abhängigkeiten">
  <img src="https://img.shields.io/badge/Plattform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey?style=flat-square" alt="Plattformen">
  <a href="https://huggingface.co/datanito/Datanito-OSS-1-1.5B"><img src="https://img.shields.io/badge/Modell-Datanito--OSS--1--1.5B-yellow?style=flat-square" alt="Modell auf Hugging Face"></a>
</p>

<p align="center">[English](README.md) | <b>Deutsch</b></p>

<p align="center"><b>Ihr eigenes KI-Labor, auf Ihrem eigenen Rechner.</b><br>
Eine private lokale KI-Workstation von <a href="https://datanito.com">Datanito</a> — chatten Sie mit persistentem Gedächtnis, Bilder inspizieren, im Web suchen, berechtigungsgesteuerte Datei-Tools ausführen und jedes OpenAI-kompatible Modell einbinden. Nichts verlässt Ihren Computer, außer auf Ihre ausdrückliche Anfrage hin. Entwickelt für den Einsatz in der EU, den USA und international.</p>

<p align="center"><img src="assets/demo.gif" alt="LLM Edge Runtime Demo: lokaler Chat, Agenten-Dateierstellung, fundierte Websuche und Themenwechsel" width="100%"></p>

<details>
<summary>UI-Vorschau &amp; WebM-Demo</summary>

<p align="center"><img src="assets/ui.png" alt="LLM Edge Runtime Web-UI: Seitenleiste, Chat-Composer und Start-Prompts" width="100%"></p>

<p align="center"><a href="assets/demo.webm">Demo ansehen (WebM)</a></p>

</details>

## Was es tut

LLM Edge Runtime sitzt vor Ihrem Modellserver — `llama.cpp`, Ollama, vLLM oder einem beliebigen OpenAI-kompatiblen Anbieter — und verwandelt ihn in eine vollständige, plattformübergreifende Workstation:

| Fähigkeit | Details |
| :-- | :-- |
| **Chat-Workstation** | Hash-verlinkbare Unterhaltungen (`#/chat/<id>`), Anpinnen, Bearbeiten-und-erneut-senden, Regenerieren, Projekte, Dark/Light-Designs, vollständige Tastaturkürzel |
| **Jedes Modell, lokal oder remote** | Betreiben Sie das mitgelieferte 1.5B lokal, oder fügen Sie OpenAI, OpenRouter, Groq, Together, LM Studio, LocalAI oder ein Unternehmens-Gateway hinzu unter Einstellungen → Modell → Externe Anbieter. Das Modellmenü leitet jede Anfrage an den richtigen Endpunkt |
| **Gedächtnis, das haftet** | Erfasst Name, Präferenzen, Arbeit und Standort aus natürlichen Sätzen, dedupliziert Einträge, stellt Kontext nur bei passenden Abfragen bereit und beantwortet Erinnerungsfragen strikt aus dem Speicher |
| **Vision** | Bilder anhängen und lokal Fragen stellen (Projektor des Modells erforderlich; siehe Schnellstart) |
| **Sandboxed Agenten-Tools** | Dateien erstellen, schreiben, anhängen, verschieben, auflisten und lesen — innerhalb eines einzelnen Workspace-Roots, mit beobachtbaren Tool-Karten, Finder-Anzeige und optionalem **Erst-fragen-Erlaubnis-Modus** |
| **Self-Serve-Websuche** | `@search` und `@web` im Composer (bare Domains werden unterstützt), Auto-Suche bei zeitkritischen Anfragen und ein `web_search`-Tool im Agenten-Modus |
| **Aufwand &amp; RAM-Governor** | Instant / Balanced / Deep Thinking, gepaart mit Eco / Balanced / Performance Ressourcenmodi — überspringt Reasoning-Token bei einfachen Turns und deckelt durchlaufendes Nachdenken |
| **Drop-in OpenAI-API** | `/v1/chat/completions` mit SSE-Streaming, Prompt-Cache, null Laufzeit-Abhängigkeiten und Bindung an `127.0.0.1` standardmäßig |
| **Bereit für den Guardrails-Stack** | Erkennt die Datanito-Pakete für Privatsphäre, RAG-Grounding und Agenten-Aufsicht, wenn sie installiert sind |

<p align="center"><img src="assets/flow.svg" alt="Architektur: Oberflächen, Runtime-Kern, Agenten-Tools, Backends" width="100%"></p>

## Schnellstart

**1. Modell holen** — [Datanito-OSS-1 1.5B auf Hugging Face](https://huggingface.co/datanito/Datanito-OSS-1-1.5B): die GGUF (1,23 GB) und ihr Vision-Projektor (668 MB).

**2. Backend starten** (`llama.cpp` gezeigt; Ollama und vLLM funktionieren ebenfalls):

```bash
llama-server -m datanito-oss-1-1.5b-iq4_xs.gguf --mmproj datanito-oss-1-1.5b.mmproj \
  --jinja --reasoning-format deepseek -c 8192 -ngl 99 -fa on -ctk q8_0 -ctv q8_0 --port 8080
```

**3. Runtime installieren und starten:**

```bash
curl -fsSL https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/install.sh | sh
# …oder manuell:
pip install git+https://github.com/miladsaraf/llm-edge-runtime.git
llm-edge doctor   # hardware, RAM plan, recommended backend command
llm-edge up --backend llamacpp --endpoint http://127.0.0.1:8080 --model datanito-oss-1:1.5b-iq4_xs
```

Öffnen Sie **http://127.0.0.1:8787** — der Composer fokussiert automatisch; drücken Sie den Schraubenschlüssel-Knopf, um den Agenten-Modus zu aktivieren, wenn Dateien erstellt werden sollen.

Probieren Sie es ohne Modell mit `llm-edge up --backend demo`, oder zeigen Sie einen beliebigen vorhandenen OpenAI-SDK-Client auf `http://127.0.0.1:8787/v1`:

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

## Bringen Sie Ihren eigenen Modell-Anbieter ein

Die Runtime ist nicht an Datanito-Modelle gebunden. Fügen Sie jeden Endpunkt hinzu, der die OpenAI-API spricht:

**In der UI** — Einstellungen → Modell → *Externe Anbieter*: Name, Basis-URL, Modell-ID, optionaler API-Schlüssel → **Anbieter hinzufügen**. Er erscheint im Modellmenü; die Auswahl sendet die Anfragen dieser Unterhaltung an den Anbieter, während der Rest der App lokal weiterarbeitet.

**Von der CLI:**

```bash
# OpenAI
llm-edge up --backend openai --endpoint https://api.openai.com --model gpt-4o-mini

# A local LM Studio / LocalAI / vLLM server
llm-edge up --backend openai --endpoint http://127.0.0.1:1234 --model local-model
```

Schlüssel werden nur in `~/.llm-edge-runtime/providers.json` gespeichert (Modus `0600`), in jeder API-Antwort maskiert und nur an den von Ihnen konfigurierten Endpunkt gesendet. Nichts wird über Datanito geleitet.

## Performance, ehrlich

Die Runtime selbst leistet keine GPU-Arbeit — Geschwindigkeit entsteht durch Wiederverwendung und Routing: `cache_prompt` KV-Wiederverwendung über Turns hinweg, ein exakter Prompt-Cache (wiederholte Fragen beantworten in ~0.0s), Aufwand-Routing, das Reasoning-Token bei einfachen Prompts überspringt, und ein RAM-Governor (`q8_0` KV-Cache, Flash-Attention, plan-dimensionierte Batches). Der Stack läuft auf **NVIDIA (CUDA), AMD (ROCm/Vulkan), Intel-GPUs, Apple Silicon (Metal) und reinen CPU-Maschinen** unter Linux, macOS und Windows — über `llama.cpp`, Ollama, vLLM oder einen Remote-Anbieter; der Governor erkennt verfügbaren RAM/VRAM und dimensioniert die Budgets entsprechend. Auf einer 16-GB-Basismaschine beantwortet das mitgelieferte 1.5B einfache Turns in ~1s und generiert mit **~40 tok/s Median (gemessen 37–44 tok/s auf dieser Basis)**; lange Texte und Bilder sind langsamer. Der Overhead des Gateways selbst (mit Demo-Backend, ohne Modell) ist unten gemessen — reproduzierbar mit `python benchmarks/bench.py`:

<p align="center"><img src="assets/benchmark.svg" alt="Gemessener Gateway-Overhead" width="100%"></p>

## Wie es sich vergleicht

| | LLM Edge Runtime | Roher llama.cpp-Server | Cloud-Chatbots |
| :-- | :-- | :-- | :-- |
| Läuft zu 100 % auf Ihrer Hardware | Ja | Ja | Nein |
| Persistentes Gedächtnis & Projekte | Eingebaut | Nein | Plattformabhängig |
| Agenten-Dateitools mit Erlaubnis-Prompts | Ja | Nein | Variiert / keine |
| Vision (Bilder) | Ja | Mit Projektor | Ja |
| Eingebaute Websuche | Ja | Nein | Ja |
| Jeder OpenAI-kompatible Anbieter | Ja | Nein | Nein |
| Kosten nach dem Download | $0 | $0 | Abo / pro Token |

## Sicherheit &amp; Privatsphäre

- **Lokal per Standard:** bindet an `127.0.0.1`, null Telemetrie, und sämtliches Gedächtnis, alle Chats und Tools bleiben auf Ihrer Platte (`~/.llm-edge-runtime`).
- **Sandboxed Agent:** jeder Dateipfad wird innerhalb eines einzelnen Workspace-Roots aufgelöst; Systempfade sind blockiert, Dateigrößen sind gedeckelt, und es gibt kein Delete-Tool.
- **Erst-fragen-Erlaubnis:** mutierende Operationen können eine ausdrückliche Allow/Deny-Bestätigung im Composer verlangen, bevor irgendetwas geändert wird.
- **Gehärtetes Abrufen:** SSRF-geschütztes Web-Fetch/-Search (Public-IP-Prüfungen, Redirect-Revalidierung, Größen-Caps); Geheimnisse und PII-förmiger Text werden aus dem Gedächtnis abgelehnt.
- **Provider-Schlüssel bleiben lokal:** gespeichert mit `0600`-Rechten, in API-Antworten maskiert und niemals geloggt.
- **EU-bereit:** entwickelt für DSGVO-konforme lokale Verarbeitung (Daten bleiben auf Ihrer Infrastruktur) und EU-AI-Act-Transparenz, dokumentiert in der Modellkarte — für Organisationen in der EU, den USA und international. Siehe [SECURITY.md](SECURITY.md) für Meldungen und das vollständige Sicherheitsmodell.

## Modelle

- **Datanito-OSS-1 1.5B (bereit):** [Hugging Face](https://huggingface.co/datanito/Datanito-OSS-1-1.5B) — IQ4_XS GGUF + Vision-Projektor. Dies ist das heute zu nutzende Release; die Runtime nutzt es standardmäßig.
- **Jedes Modell, das Ihr Backend bereits bereitstellt, funktioniert ebenfalls** (`--model <name>`), einschließlich Remote-Anbieter aus den Einstellungen. Siehe [docs/DISTRIBUTION-AND-MODEL-CARD.md](docs/DISTRIBUTION-AND-MODEL-CARD.md) zum Vertriebsstatus.

## FAQ

**Brauche ich eine GPU?** Nein. CUDA, ROCm/Vulkan, Intel-GPUs, Apple Silicon Metal und reine CPU-Maschinen funktionieren alle über `llama.cpp`; der Governor dimensioniert den Plan nach der gefundenen Maschine.

**Welche Hardware und welches OS brauche ich?** Linux, macOS oder Windows auf jedem modernen Laptop oder Desktop. Das mitgelieferte 1.5B (`IQ4_XS`, 1,23 GB) passt über den Eco-Governor auch in kleinere Speicherbudgets. Größere Modelle folgen den Speicherregeln Ihres Backends (`llama.cpp` Partial-Offload mit `-ngl` verteilt Layer zwischen GPU und System-RAM).

**Kann ich GPT-4o, Claude oder ein gehostetes Open-Modell verwenden?** Ja — fügen Sie jeden OpenAI-kompatiblen Endpunkt hinzu unter Einstellungen → Modell → Externe Anbieter. Provider-spezifische Funktionen (Vision, Tools) hängen davon ab, was der Anbieter unterstützt.

**Wird irgendetwas in die Cloud gesendet?** Nur, wenn Sie Websuche/-abruf aufrufen, ein Modell herunterladen oder ausdrücklich einen Remote-Anbieter wählen. Lokale Inferenz, Gedächtnis und Tools verlassen die Maschine niemals.

**Warum ist es schnell für ein Gateway?** `cache_prompt` KV-Wiederverwendung über Turns hinweg, ein exakter Prompt-Cache, Aufwand-Routing (Reasoning-Token nur, wenn sie helfen), ein hartes Reasoning-Budget und `q8_0` KV-Cache mit Flash-Attention — die gemessenen Zahlen oben stammen von diesem Stack, nicht vom rohen Engine allein.

**Können meine vorhandenen Tools oder Agenten es nutzen?** Ja — alles, was die OpenAI-API spricht, kann auf `http://127.0.0.1:8787/v1` zeigen, und Agenten-Modus-Tools werden API-Clients, die `tools` nativ übergeben, ebenfalls angeboten.

## Grenzen

- Ein 1.5B-Modell ist ein 1.5B-Modell: langes Nachdenken, sehr lange Dokumente und exakte Arithmetik werden nachlassen — die Runtime mildert ab (Routing, Retries, fundierte Suche), kann aber Skalierung nicht aufheben. Vision ist in dieser Größe experimentell.
- Remote-Anbieter werden wie besehen genutzt: Qualität, Latenz, Kosten und Datenbehandlung folgen den Bedingungen des Anbieters.
- Standardmäßig keine Authentifizierung; wenn Sie über localhost hinaus binden, setzen Sie `--api-key` hinter einem ordnungsgemäßen Reverse-Proxy.
- Der Prompt-Cache liefert gespeicherte Antworten für identische Prompts zurück; Regenerieren umgeht ihn, und Antworten, die immer frisch sein müssen, sollten den Cache deaktivieren.
- Noch nicht auf PyPI; Installation von GitHub.

## Von Datanito

Gebaut von [Datanito](https://datanito.com) — angewandte KI, lokale Modelle und agentische Workflows. Begleitende Guardrail-Pakete (wie [llm-pii-shield](https://github.com/miladsaraf/llm-pii-shield), RAG-Grounding-Checks und Agenten-Aufsicht) docken an das Skills-System an, wenn sie installiert sind.

## Lizenz

Apache-2.0. Copyright (c) 2026 [Milad Saraf](https://miladsaraf.com), [Datanito](https://datanito.com). Siehe [LICENSE](LICENSE). Der Code ist Apache-2.0; die Namen und Logos LLM Edge Runtime und Datanito sind reservierte Marken (siehe [NOTICE](NOTICE)) und dürfen nicht zur Kennzeichnung eines Derivats verwendet werden. Fragen und Sicherheitsmeldungen: info@miladsaraf.com (siehe [SECURITY.md](SECURITY.md)).

*Zuordnung &amp; Roadmap: Datanito-OSS-1 1.5B ist ein Fine-Tune von Qwen/Qwen3.5-2B (Apache-2.0); vollständige Herkunft auf seiner Hugging-Face-Karte. Größere Varianten sind für ein späteres Release geplant; veröffentlicht ist ausschließlich das 1.5B.*
