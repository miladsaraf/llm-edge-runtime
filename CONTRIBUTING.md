# Contributing to llm-edge-runtime

Thanks for helping build private local AI. By contributing you agree to license your work under Apache-2.0 (see [LICENSE](LICENSE) and [NOTICE](NOTICE) for the trademark reservation on names/logo).

## Setup

```bash
git clone https://github.com/miladsaraf/llm-edge-runtime.git
cd llm-edge-runtime
pip install -e . pytest
```

Zero runtime dependencies is a hard rule: the runtime itself uses only the Python standard library, so please don't add imports that pull in frameworks. (Optional integrations detect their packages at runtime.)

## Before you open a PR

1. Fork and branch from `main`.
2. Run the full check suite — must be green:
   ```bash
   PYTHONPATH=src python3 -m pytest -q
   node --check src/llm_edge_runtime/ui/app.js
   python3 -m py_compile src/llm_edge_runtime/*.py
   ```
3. Add or update tests for behavior changes (memory extraction, tool execution, formatting, cache). Small models make regressions easy to miss — pin them with a test.
4. If you touch the UI, verify in a real browser at desktop and mobile widths, dark and light themes. No gradients, no emoji-as-icons (use the SVG sprite in `ui/icons.svg`), grayscale UI tokens only.
5. Update `CHANGELOG.md` under the current unreleased heading, and keep README claims accurate — we publish measured numbers only.

## Branch & pull-request workflow

- Never commit directly to `main`. Use one focused branch per change: `docs/…`, `test/…`, `fix/…`, `ci/…`.
- Open an issue first for anything beyond a typo, and reference it in the PR (`Closes #123`).
- The full check suite above must be green locally *and* in CI before merge. Keep each PR to one real improvement — no empty or cosmetic-only PRs.

## Reporting bugs

Open an issue with: version (`/v1/health`), backend + exact start commands, the prompt/turn that failed, and what you expected. For anything security-sensitive, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.
