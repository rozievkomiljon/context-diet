# Hydrogen (`context-diet`)

**Hydrogen** is a zero-dependency AST & structural skeleton extractor CLI and universal AI Agent Skill (`SKILL.md`). It distills Python, TypeScript, JavaScript, and Rust repositories into ranked, framework-aware skeletons in **Markdown**, **JSON**, or **Tree** formats—cutting discovery token consumption by **86%–93%** before an agent opens a single full implementation file.

Repository: [https://github.com/rozievkomiljon/context-diet](https://github.com/rozievkomiljon/context-diet) · Release: `v1.0.0` · License: MIT

---

## Measured Benchmarks (Self-Scan)

Measured directly on this repository (`5` Python source files, `31,502` raw tokens):

| Output Format | Raw Tokens | Diet Tokens | Token Reduction |
| :--- | :---: | :---: | :---: |
| `--format markdown` | 31,502 | 4,172 | **86.8% saved** |
| `--format tree` | 31,502 | 2,181 | **93.1% saved** |

---

## Key Capabilities

- **Zero Runtime Dependencies**: Pure Python 3.10+ standard library (`dependencies = []`). Works standalone as a single script (`scripts/extract_skeleton.py`) or as an installed CLI (`hydrogen` / `context-diet`).
- **Multi-Language Structural Extraction**:
  - **Python (`.py`)**: AST extraction of constants, `__all__`, classes, nested classes, typed attributes, DB fields (truncated at 70 chars), `def`/`async def` signatures, decorators, first-line docstrings, and Django `urlpatterns`.
  - **TypeScript / JavaScript (`.ts`, `.tsx`, `.js`, `.jsx`)**: Lexical extraction of `export interface`, `export type`, `export enum`, `export class`, `export [async] function`, and exported arrow functions with nested braces and generics (`<T extends Record<string, unknown>>`).
  - **Rust (`.rs`)**: Brace-aware extraction of `pub struct`, `struct`, `pub enum`, `enum`, `pub trait`, `trait`, `pub type`, `pub const`/`pub static`, `impl` blocks, `pub fn`/`pub async fn`, and `#[tauri::command]` / `#[derive(...)]` attributes.
- **Framework-Aware Header Tags**: Automatically detects `[Django Models]`, `[DRF Serializers]`, `[Django URLs]`, `[FastAPI Routes]`, `[Tauri Commands]`, and Next.js App Router paths (`[Next.js Page: /dashboard/[id]]`, `[Next.js API Route: /api/auth]`, ignoring route groups like `(auth)`).
- **Architectural Ranking & Budget Enforcement**: Ranks models, routes, configs, and entrypoints ahead of services/views, and puts tests/fixtures last—enforcing `--max-tokens` with an omitted-files directory summary and `--focus` keyword boosting.
- **`.gitignore` & Incremental Hash Cache**: Respects root/nested `.gitignore` rules (`!` negations included) and caches parsed skeletons in the OS temp directory using `(mtime_ns, size, sha256)` validation so repeat runs take milliseconds without polluting the repo.

---

## Installation

### 1. AI Agent Skill Install (No Package Install Required)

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
Agents run `python3 scripts/extract_skeleton.py . --stats` directly with zero dependencies.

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

## Quick Usage Examples

```bash
# 1. Macro overview of a large repo (1 line per file)
hydrogen . --format tree --stats

# 2. Detailed Markdown skeleton focused on specific domains
hydrogen . --focus auth,billing --max-tokens 6000 --stats

# 3. Filter to backend Python and Rust/Tauri commands
hydrogen . --lang py,rs --stats

# 4. Machine-readable JSON output within a token budget
hydrogen . --format json --max-tokens 4000 --stats

# 5. Standalone execution without installation
python3 scripts/extract_skeleton.py . --stats
```

---

## CLI Reference

| Flag | Default | Description |
| :--- | :--- | :--- |
| `path` | `.` | Target directory or single file to scan (POSIX-normalized output). |
| `--format` | `markdown` | Output format: `markdown`, `json`, or `tree`. |
| `--focus` | `None` | Comma-separated keywords to boost matching paths, tags, or symbols. |
| `--max-tokens` | `12000` | Maximum estimated output tokens (`len(text) // 4`); always includes top-1 file. |
| `--max-files` | `150` | Maximum number of ranked source files to parse. |
| `--lang` | `None` | Comma-separated language filters (`py`, `python`, `ts`, `tsx`, `typescript`, `js`, `jsx`, `javascript`, `rs`, `rust`). |
| `--no-gitignore` | `False` | Do not exclude files matched by `.gitignore` rules. |
| `--local-cache` | `False` | Store cache at `<target>/.hydrogen_cache.json` instead of OS temp directory. |
| `--no-cache` | `False` | Bypass cache reads/writes and force a fresh parse. |
| `--stats` | `False` | Print file count, token reduction, and cache hits/misses to `stderr`. |
| `--version` | — | Print `hydrogen 1.0.0` and exit. |

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
