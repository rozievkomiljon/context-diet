# Hydrogen (`context-diet`)

**Hydrogen** is a zero-dependency AST & structural skeleton extractor CLI and universal AI Agent Skill (`SKILL.md`). It distills Python, TypeScript, JavaScript, and Rust codebases into compact, cached, prioritized, framework-aware skeletons in **Markdown**, **JSON**, or **Tree** formats within a strict token budget.

Repository: `https://github.com/rozievkomiljon/context-diet`

## Why Hydrogen Exists

AI coding agents routinely burn tens of thousands of context tokens just discovering where classes, routes, models, types, and Tauri commands live. Hydrogen puts your repository on a **context diet**:

- **70–90% token reduction** before an agent opens a single full implementation file.
- **Incremental metadata + SHA-256 cache**: Reuses parsed skeletons when `(mtime_ns, size)` or `sha256` match; stored cleanly in the OS temp directory by default (zero repo pollution), with opt-in `--local-cache` and `--no-cache` flags.
- **Multi-format output (`--format`)**: Choose between `markdown` (detailed signatures), `tree` (1-line-per-file macro outline for 300+ file monorepos), or `json` (machine-readable `meta`/`files`/`omitted` payload).
- **Architectural importance ranking**: Surfaces models, schemas, serializers, routes/URLs, entrypoints, and configs first; services/views/pages second; and tests/fixtures last—deterministically across OSes.
- **Token budget & focus boosting**: Enforces `--max-tokens` (default `12000`) with an omitted-files summary, and supports `--focus <keywords>` to pull matching modules straight to the top.
- **`.gitignore`-aware traversal**: Parses root and nested `.gitignore` rules (wildcards, directory rules, anchored paths, and `!` negations).
- **Zero third-party dependencies**: Built strictly with the Python 3.10+ standard library (`ast`, `pathlib`, `re`, `hashlib`, `json`, `tempfile`, `os`, `sys`, `argparse`).
- **Framework-aware intelligence**: Automatically annotates Django Models, DRF Serializers, Django `urls.py` route tables, FastAPI routes, Next.js App Router URLs, and Tauri Rust commands.

## What It Extracts

- **Python (`.py`) via `ast`**: Top-level uppercase constants, `__all__`, classes (bases, nested classes, typed attributes, DB fields truncated at 70 chars), `def`/`async def` signatures, decorators, first-line docstrings, and Django `urlpatterns`.
- **TypeScript / JavaScript (`.ts`, `.tsx`, `.js`, `.jsx`)**: `export interface`, `export type`, `export enum`, `export class`, `export [async] function`, and exported arrow functions with nested braces and generics (`<T extends Record<string, unknown>>`).
- **Rust (`.rs`)**: `pub struct`, `struct`, `pub enum`, `enum`, `pub trait`, `trait`, `pub type`, `pub const`, `pub static`, `impl` blocks, `pub fn`/`pub async fn`, and `#[tauri::command]` / `#[derive(...)]` attributes.

## Quick Installation

### Google Antigravity

```bash
git clone https://github.com/rozievkomiljon/context-diet.git .agent/skills/hydrogen
```

### Claude Code

```bash
git clone https://github.com/rozievkomiljon/context-diet.git ~/.claude/skills/hydrogen
```

### Cursor / OpenCode / Standalone CLI

```bash
git clone https://github.com/rozievkomiljon/context-diet.git
```

## CLI Usage

```bash
# Default Markdown skeleton with compression & cache stats on stderr
python3 scripts/extract_skeleton.py . --stats

# Ultra-compact 1-line-per-file tree outline for large monorepos
python3 scripts/extract_skeleton.py . --format tree --stats

# Machine-readable JSON output enforcing a token budget
python3 scripts/extract_skeleton.py . --format json --max-tokens 4000 --stats

# Boost matching modules and filter languages
python3 scripts/extract_skeleton.py . --focus auth,billing --lang py,ts --stats

# Cache control: store locally at .hydrogen_cache.json or bypass cache completely
python3 scripts/extract_skeleton.py . --local-cache --stats
python3 scripts/extract_skeleton.py . --no-cache --stats
```

Run the built-in unit test suite:

```bash
python3 -m unittest discover -s tests -v
```
