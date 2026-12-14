# Security Policy

**LLM Edge Runtime** is developed and maintained by **Datanito**. We take the security of our users and their data seriously and welcome responsible disclosure from the security community.

## Reporting a vulnerability

Please do not open a public issue with exploit details. Report security issues privately to **info@miladsaraf.com** with:

- a minimal reproduction (software version from `/v1/health`, backend, and exact commands),
- the impact you were able to demonstrate, and
- any proposed mitigation, if you have one.

We acknowledge reports within **5 business days**, investigate promptly, and coordinate a fix and disclosure timeline with the reporter. Reporters who wish to be credited will be named in the release notes. There is currently no paid bug-bounty programme; responsible reports are still very welcome and will be credited.

Please do not access, modify, or delete data that is not yours, run denial-of-service tests, or use automated scanners against any Datanito-operated service while reporting. Reproduction against your own local installation is always fine.

## Supported versions

Security fixes are released for the latest version and backported at Datanito's discretion to the current release line.

| Version | Supported |
| :-- | :-- |
| 1.0.x (current) | Yes |
| Older 0.x | No — please upgrade |

## Security model

LLM Edge Runtime is designed for deployment where prompts, documents, and memories must not leave the operator's infrastructure:

- **Local-first by default.** The server binds to `127.0.0.1`, telemetry is disabled, and chats, memories, and tool activity stay on the operator's disk. Network egress occurs only for features the user explicitly invokes (web search/fetch, remote image URLs, model downloads by the operator).
- **Sandboxed agent tools.** All file operations resolve inside a single workspace root, with system locations blocked, size caps, no delete operation, and optional ask-first permission prompts for every mutating action.
- **Hardened fetching.** Web fetch/search and remote images are SSRF-guarded (public-IP validation, redirect re-validation, size/time limits).
- **Memory safety.** Secrets and PII-shaped text (API keys, emails, phone/IBAN patterns) are rejected from persistent memory. The optional Datanito guardrail stack (`llm-pii-shield`, `rag-eval-gate`, `agent-approval`) adds redaction, citation checks, and human approval for production deployments.
- **Provider credentials stay local.** API keys for external OpenAI-compatible providers are stored in `~/.llm-edge-runtime/providers.json` with `0600` permissions, masked in every API response, never logged, and sent only to the endpoint the operator configured. Remote providers are an explicit opt-in per request.
- **Minimal supply chain.** Zero runtime dependencies — the runtime uses only the Python standard library; the model backend (llama.cpp/Ollama/vLLM) is operator-chosen.

## Privacy, GDPR and EU AI Act alignment

- **GDPR (Regulation (EU) 2016/679):** the software processes personal data only locally, on infrastructure the operator controls; Datanito does not receive prompts, documents, or memories through the runtime itself. Operators remain controllers for their deployments and should complete their own GDPR assessment; the transparency documentation in this repository (including the model cards' data provenance) is provided to support it. Data minimization is the default: query-gated memory, secret rejection, and local-only storage.
- **EU AI Act (Regulation (EU) 2024/1689):** Datanito-OSS-1 is not a general-purpose AI model with systemic risk. Model cards publish Art. 50-style transparency information for deployers — model identity, intended use, capabilities and limitations, data provenance and licences, and evaluation status — so deployers can meet their own obligations (including Art. 26 deployer duties where applicable to their use case).
- **German law:** for deployments in Germany this aligns with DSGVO/BDSG data-minimisation and purpose-limitation principles by keeping processing on-premises by default.

*This page is product security documentation, not legal advice. Organizations with compliance requirements should review the model cards and this policy with their DPO/legal counsel.*

Reports about the model weights themselves (licensing or provenance concerns) are also welcome at the same address.
