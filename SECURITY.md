# Security Policy

## Reporting a vulnerability

Please do not open a public issue with exploit details. Email **info@miladsaraf.com** with a minimal reproduction and the version you tested (`/v1/health` reports it).

This is a small open-source project maintained by one person. I aim to acknowledge reports within about 7 days and will credit reporters who want credit. There is no bug bounty and no guaranteed fix time.

## Supported versions

Only the latest release receives fixes.

| Version | Supported |
| :-- | :-- |
| 0.12.x (current) | Yes — security fixes land here first |
| Older 0.x | No — please upgrade |

## Security model (what to audit)

- **Local-first:** the server binds to `127.0.0.1` by default; no telemetry; chats/memory live in `~/.llm-edge-runtime`. Binding beyond localhost requires `--api-key` and is documented as behind-a-proxy only.
- **Agent sandbox:** all file tools resolve paths inside one workspace root (`LLM_EDGE_WORKSPACE`), block system locations, cap read/write sizes, and have no delete operation. Optional ask-first permission prompts gate every mutating call.
- **Web fetching:** SSRF-hardened (public-IP validation, redirect re-validation, size/time caps) for `@web`, `@search`, the `web_search`/`fetch_webpage` tools, and remote image URLs.
- **Memory safety:** secrets and PII-shaped text (keys, emails, phone/IBAN patterns) are rejected from persistent memory; the optional Datanito PII Shield stack redacts before prompts leave the host.
- **Dependencies:** zero runtime dependencies (Python standard library only), which keeps the supply-chain surface at the backend you choose to run.

Reports about the *model weights* (licensing/provenance concerns) are also welcome at the same address.
