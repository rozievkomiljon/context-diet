# Context Diet (`context-diet`)

> **Context Diet** — Give AI coding agents the right code context, not the whole codebase.

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Core Dependencies: Zero](https://img.shields.io/badge/Core%20Dependencies-Zero-2ea44f)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## The Problem Context Diet Solves

AI coding agents routinely burn tens of thousands of tokens reading full implementation files, unrelated modules, and boilerplate just to locate a few classes, routes, or functions. **Context Diet** solves this locally and deterministically without an LLM API key: it extracts structural skeletons, dependency blast-radius graphs, Git-changed files, and surgical symbol slices—ranking what matters for your task inside an explicit token budget.

---

## Short Terminal Demo

Captured directly from `python examples/demo.py` on the `benchmarks/fixtures/django_app` fixture:

```text
$ context-diet benchmarks/fixtures/django_app --format tree --no-cache --stats
# Context Diet Tree: `benchmarks/fixtures/django_app`

`accounts/models.py` [Django Models] -> class UserAccount(models.Model), def mark_password_updated(self, new_hash: str) -> None
`accounts/urls.py` [Django URLs] -> urlpatterns
`billing/models.py` [Django Models] -> class Invoice(models.Model), def mark_paid(self) -> None
`accounts/password_reset.py` -> def request_password_reset(email: str) -> bool, def confirm_password_reset(email: str, token: str, new_hash: str) -> bool
`accounts/tokens.py` -> def hash_reset_token(raw_token: str) -> str, def verify_reset_token(stored_digest: str, candidate: str) -> bool
`billing/ledger.py` -> def calculate_monthly_revenue(invoices: list[Invoice]) -> int, def issue_refund(invoice: Invoice, reason: str) -> str, def reconcile_pending_invoices(invoices: list[Invoice], max_age_days: int = 30) -> list[int]
`tests/test_billing.py` -> def test_revenue() -> None
`tests/test_password_reset.py` -> def test_password_reset_token_validation() -> None
[Context Diet] Files: 8 | Raw tokens: 1049 | Diet tokens: 256 | Saved: 75.6% | Cache: 0 hits, 8 misses
```

*(Note: Token counts above are heuristic `len(text) // 4` estimates; see [Benchmarks](docs/benchmarks.md).)*

---

## Installation

### CLI (`context-diet`)

```bash
# Using uv
uv tool install git+https://github.com/rozievkomiljon/context-diet.git

# Or using pipx
pipx install git+https://github.com/rozievkomiljon/context-diet.git
```

### Optional MCP Server (`context-diet[mcp]`)

```bash
# Install from GitHub (pre-PyPI):
pip install "context-diet[mcp] @ git+https://github.com/rozievkomiljon/context-diet.git"

# Or after PyPI publication:
pip install "context-diet[mcp]"
```

### Agent Skill / Standalone Script (Zero Installation)

```bash
# Google Antigravity
git clone https://github.com/rozievkomiljon/context-diet.git .agent/skills/context-diet

# Claude Code
git clone https://github.com/rozievkomiljon/context-diet.git ~/.claude/skills/context-diet

# Run standalone without installing
python3 scripts/extract_skeleton.py . --stats
```

> **Backward Compatibility**: The legacy `hydrogen` CLI entrypoint and `hydrogen` package remain available as a deprecated compatibility alias forwarding to `context-diet`.

---

## Task-Aware Example

Ask Context Diet to build a focused context pack and machine-readable manifest for a specific engineering task:

```bash
context-diet . \
  --task "Add password reset to the Django application" \
  --max-tokens 6000 \
  --format json \
  --manifest
```

Context Diet scores every file using explicit, explainable `RankSignal` deltas (architectural tier, task path/symbol/framework matches, dependency neighbors, related tests, and optional `--changed` Git modifications), enforces `--max-tokens`, and records every selected and omitted item in a versioned `Manifest` (`schema_version: "2.0"`).

Additional surgical workflows:

```bash
# Slice a single class, function, or Class.method with exact line numbers
context-diet . --symbol AuthManager.verify_password

# Inspect direct imports and multi-hop reverse dependencies (blast radius)
context-diet . --deps accounts/models.py

# Boost Git-changed files and their 1-hop reverse dependents
context-diet . --changed --stats
```

---

## MCP Integration

Context Diet ships an optional local `stdio` MCP server (`context-diet-mcp`) exposing 6 tools powered by the exact same core engine:

- `analyze_repository`
- `build_context_pack`
- `get_symbol_context`
- `get_dependencies`
- `get_change_impact`
- `explain_selection`

Tested configuration examples for **Claude Code**, **Cursor**, **Codex CLI**, **OpenCode**, and **Google Antigravity** are documented in [docs/mcp.md](docs/mcp.md).

---

## Supported Languages & Frameworks

| Language / Framework | Capabilities |
| :--- | :--- |
| **Python (`.py`)** | `ast`-parsed constants, `__all__`, classes, nested classes, typed attributes, DB fields, `def`/`async def` signatures, decorators, first-line docstrings, imports, and symbol slicing (`L{start}-L{end}`). |
| **TypeScript / JavaScript (`.ts`, `.tsx`, `.js`, `.jsx`)** | Lexical scanner for `export interface`, `type`, `enum`, `class`, `function`, and arrow functions (nested-brace & generic safe), static/relative/`@/` imports, and symbol slicing. |
| **Rust (`.rs`)** | `pub struct`, `enum`, `trait`, `impl` blocks, `pub fn`/`pub async fn`, `#[derive(...)]`, `#[tauri::command]`, `mod` / `use crate::...` imports, and symbol slicing. |
| **Django & DRF** | Tags `[Django Models]`, `[DRF Serializers]`, and `[Django URLs]` with full `urlpatterns` extraction. |
| **FastAPI** | Tags `[FastAPI Routes]` on `@app.<method>` and `@router.<method>` endpoints. |
| **Next.js App Router** | Resolves `page.*`, `layout.*`, `route.*`, `loading.*`, `error.*`, and `middleware.*` URL routes while ignoring route groups like `(auth)`. |
| **Tauri** | Detects `#[tauri::command]` handlers and tags files `[Tauri Commands]`. |

---

## Benchmark Methodology & Results

Reproducible benchmarks live in [benchmarks/run_benchmarks.py](benchmarks/run_benchmarks.py) across pinned Python/Django, TypeScript/Next.js, and Rust/Tauri fixtures. Token counts are reported using the **`chars_div_4`** heuristic (`len(text) // 4`)—explicitly an estimate, not exact model tokenization—alongside raw byte counts and retrieval recall/precision:

| Scenario | Files (Sel/Tot) | Raw Est. Tokens | Selected Est. Tokens | Est. Reduction | Recall | Precision | Cold (ms) | Warm (ms) | Warm Cache |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Python / Django | 5/8 | 1049 | 571 | 45.6% | 1.00 | 0.80 | 11.40 | 6.59 | 8h/0m |
| TypeScript / Next.js | 3/6 | 549 | 295 | 46.3% | 1.00 | 0.67 | 6.19 | 6.37 | 6h/0m |
| Rust / Tauri | 3/4 | 389 | 297 | 23.7% | 1.00 | 0.67 | 4.14 | 1.96 | 4h/0m |

See [docs/benchmarks.md](docs/benchmarks.md) for full reproduction steps, byte-level metrics, and fixture notes.

---

## Architecture Overview

Context Diet separates pure Python 3.10+ stdlib intelligence (`src/context_diet/core/`) from adapters (`src/context_diet/adapters/cli.py`, `src/context_diet/adapters/mcp_server.py`). Every core stage—scanning, parsing, dependency resolution, explainable ranking, budgeting, and manifest generation—is deterministic and reusable across CLI, Python API (`build_context_pack`), standalone script (`scripts/extract_skeleton.py`), and MCP.

See [docs/architecture.md](docs/architecture.md) for the full module breakdown.

---

## Privacy & Security

- **100% Local-First**: Zero network calls, zero telemetry, zero LLM API keys required.
- **Symlink & Traversal Containment**: Symlinks or paths resolving outside the scanned root are blocked with explicit warnings.
- **Sensitive File Exclusion**: Automatically skips `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.crt`, `id_rsa*`, `id_ed25519*`, `.npmrc`, `.pypirc`, `.netrc`, `credentials.json`, and `secrets.*`.
- **Binary & Size Guards**: Skips NUL-byte binary files and files exceeding 1 MB (`1,048,576` bytes).
- **Clean Repositories**: Incremental `(mtime_ns, size, sha256)` cache defaults to the OS temp directory (`context_diet_cache/`).

See [SECURITY.md](SECURITY.md) for details.

---

## Roadmap

- Go (`.go`) structural parser, `go.mod` dependency resolution, and symbol slicing.
- FastAPI `APIRouter(prefix=...)` endpoint aggregation.
- SQL / Prisma schema extractors.
- Optional exact-tokenizer benchmark plugin (`tiktoken`) in benchmarks while keeping core zero-dependency.

---

## Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, engineering principles, and `good first issue` ideas, plus [CHANGELOG.md](CHANGELOG.md) for release history.

---

## License

Licensed under the [MIT License](LICENSE). Copyright (c) 2026 Komiljon Roziyev.
