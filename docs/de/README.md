# LLM Edge Runtime — Deutsche Kurzbeschreibung

**Ihre eigene KI-Arbeitsumgebung auf Ihrem eigenen Rechner.** Eine lokale, OpenAI-kompatible Workstation von Datanito: Chat mit persistentem Gedächtnis, Bildanalyse, Websuche, berechtigungsgesteuerte Datei-Tools und beliebige OpenAI-kompatible Modelle — nichts verlässt Ihren Computer, außer auf Ihren Wunsch.

## Fähigkeiten

| Fähigkeit | Details |
| :--- | :--- |
| Chat-Workstation | Konversationen mit festen Links, Pinning, Bearbeiten & erneut senden, Projekte, Hell-/Dunkelmodus |
| Jedes Modell | Mitgeliefertes 1.5B-Modell lokal oder beliebige OpenAI-kompatible Anbieter (OpenAI, OpenRouter, Groq, LM Studio …) |
| Persistentes Gedächtnis | Erfasst Name, Präferenzen, Arbeit und Standort; kontextgesteuerte Erinnerung |
| Vision | Bilder anhängen und lokal Fragen stellen |
| Sandboxed Agent-Tools | Dateien in einem Workspace-Root erstellen, schreiben, verschieben, lesen — optional mit Erlaubnis-Abfrage |
| Websuche | `@search` / `@web` im Composer und automatische Suche bei zeitkritischen Fragen |
| RAM-Governor | Leistungsmodi von Eco bis Performance mit Token-Budgets |

Schnellstart:

```bash
curl -fsSL https://raw.githubusercontent.com/miladsaraf/llm-edge-runtime/main/install.sh | sh
llm-edge up --backend llamacpp --endpoint http://127.0.0.1:8080 --model datanito-oss-1:1.5b-iq4_xs
# http://127.0.0.1:8787 öffnen
```

Die vollständige Dokumentation (Englisch) finden Sie im [Haupt-README](../README.md).
