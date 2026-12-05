<div align="center">

# ⚗️ Hydrogen (`context-diet`)

**Zero-dependency AST & structural code skeleton extractor CLI and universal AI Agent Skill.**
Cut repository discovery token usage by **85–93%** before reading a single full implementation file.

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Zero-2ea44f)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Release: v1.0.0](https://img.shields.io/badge/Release-v1.0.0-blue)](https://github.com/rozievkomiljon/context-diet/releases/tag/v1.0.0)

</div>

---

## Why Hydrogen?

AI coding agents (Google Antigravity, Claude Code, Cursor, OpenCode) routinely burn tens of thousands of tokens just locating models, routes, types, and entrypoints. **Hydrogen** puts any codebase on a **context diet**:

- **Zero Runtime Dependencies**: Built strictly on the Python 3.10+ standard library (`dependencies = []`). Works both as a standalone script (`scripts/extract_skeleton.py`) and as an installed CLI (`hydrogen` / `context-diet`).
- **Low-RAM & Cross-Platform**: Streams files one by one without loading the entire repository into memory, and normalizes every output path with `.as_posix()`.
- **Smart Architectural Ranking**: Surfaces database models, schemas, serializers, API routes/URLs, entrypoints, and configs first; services/views/pages second; and tests/fixtures last.
- **Token Budget & Focus Boosting**: Enforces `--max-tokens` (default `12000`) with an omitted-directory summary footer, and supports `--focus <keywords>` to pull relevant modules to the top.
- **`.gitignore` & Incremental Hash Cache**: Respects root and nested `.gitignore` rules (`!` negations included) and caches parsed skeletons in the OS temp directory via `(mtime_ns, size, sha256)` validation—leaving zero clutter in target repositories.

---

## Benchmark Comparison (Self-Scan)

Measured directly on this repository (`5` Python source files, `31,502` raw tokens):

| Mode | Command | Raw Tokens | Diet Tokens | Token Savings |
| :--- | :--- | :---: | :---: | :---: |
| **Detailed Markdown** | `hydrogen . --format markdown --stats` | 31,502 | 4,172 | **86.8% saved** |
| **Macro Tree Outline** | `hydrogen . --format tree --stats` | 31,502 | 2,181 | **93.1% saved** |

---

## Multi-Language & Framework Intelligence

| Language / Framework | What Hydrogen Extracts & Annotates |
| :--- | :--- |
| **Python (`.py`)** | `ast`-parsed constants, `__all__`, classes & nested classes, typed attributes, DB fields (truncated at 70 chars), `def`/`async def` signatures, decorators, and first-line docstrings. |
| **TypeScript / JS (`.ts`, `.tsx`, `.js`, `.jsx`)** | Lexical scanner for `export interface`, `export type`, `export enum`, `export class`, `export [async] function`, and exported arrow functions—safe on nested braces and generics (`<T extends Record<string, unknown>>`). |
| **Rust (`.rs`)** | `pub struct`, `struct`, `pub enum`, `enum`, `pub trait`, `trait`, `pub type`, `pub const`/`pub static`, `impl` blocks, `pub fn`/`pub async fn`, and `#[tauri::command]` / `#[derive(...)]` attributes. |
| **Django & DRF** | Tags `[Django Models]`, `[DRF Serializers]`, and `[Django URLs]`—extracting every `path(...)`, `re_path(...)`, and `include(...)` inside `urlpatterns` cleanly without truncation. |
| **FastAPI** | Tags `[FastAPI Routes]` on files defining `@app.<method>(...)` or `@router.<method>(...)` endpoints. |
| **Next.js App Router** | Resolves `page.*`, `layout.*`, `route.*`, `loading.*`, `error.*`, and `middleware.*` to clean URL paths while ignoring route groups (`(auth)`)—e.g., `[Next.js Page: /dashboard/[id]]`, `[Next.js API Route: /api/auth]`. |
| **Tauri (Rust)** | Detects `#[tauri::command]` handlers and tags files with `[Tauri Commands]`. |

---

## Quick Start

### 1. AI Agent Skill Install (Zero Installation Required)

**Google Antigravity**
```bash
git clone https://github.com/rozievkomiljon/context-diet.git .agent/skills/hydrogen
```

**Claude Code**
```bash
git clone https://github.com/rozievkomiljon/context-diet.git ~/.claude/skills/hydrogen
```

**Cursor / OpenCode**
```bash
git clone https://github.com/rozievkomiljon/context-diet.git
```

Agents can run `python3 scripts/extract_skeleton.py . --stats` immediately with zero external dependencies.

### 2. Global CLI Install (`hydrogen` / `context-diet`)

**Using `uv`**
```bash
uv tool install git+https://github.com/rozievkomiljon/context-diet.git
```

**Using `pipx`**
```bash
pipx install git+https://github.com/rozievkomiljon/context-diet.git
```

---

## CLI Examples

```bash
# 1. Macro 1-line-per-file overview for large monorepos (300+ files)
hydrogen . --format tree --stats

# 2. Detailed Markdown skeleton focused on specific domain keywords
hydrogen . --focus auth,billing --max-tokens 6000 --stats

# 3. Filter to backend Python and Rust/Tauri code only
hydrogen . --lang py,rs --stats

# 4. Machine-readable JSON payload within a strict token budget
hydrogen . --format json --max-tokens 4000 --stats

# 5. Standalone script execution (identical output, no install required)
python3 scripts/extract_skeleton.py . --stats
```

---

## CLI Reference

| Flag | Default | Description |
| :--- | :--- | :--- |
| `path` | `.` | Target directory or single file to scan (POSIX-normalized output). |
| `--format` | `markdown` | Output format: `markdown`, `json`, or `tree`. |
| `--focus` | `None` | Comma-separated keywords to boost matching paths, tags, or symbols to the top. |
| `--max-tokens` | `12000` | Maximum estimated output tokens (`len(text) // 4`); always includes top-1 file. |
| `--max-files` | `150` | Maximum number of ranked source files to parse. |
| `--lang` | `None` | Comma-separated language filters (`py`, `python`, `ts`, `tsx`, `typescript`, `js`, `jsx`, `javascript`, `rs`, `rust`). |
| `--no-gitignore` | `False` | Do not exclude files matched by `.gitignore` rules. |
| `--local-cache` | `False` | Store cache at `<target>/.hydrogen_cache.json` instead of OS temp directory. |
| `--no-cache` | `False` | Bypass cache reads/writes and force a fresh parse. |
| `--stats` | `False` | Print file count, token savings, and cache hits/misses to `stderr`. |
| `--version` | — | Print `hydrogen 1.0.0` and exit. |

---

## Development & Tests

```bash
python3 -m unittest discover -s tests -v
```

Licensed under the [MIT License](LICENSE).
