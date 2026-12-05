---
name: hydrogen
description: Zero-dependency AST and structural skeleton extractor for Python, TypeScript, JavaScript, and Rust. Run before reading full source files to reduce context token usage by 85-93%.
---

# Hydrogen — Structural Context Diet Skill

Run **Hydrogen** before opening or reading multiple full source files. Hydrogen works standalone via `scripts/extract_skeleton.py` (Python 3.10+ stdlib only) or via the `hydrogen` / `context-diet` CLI.

## Agent Decision Rules

1. **Large or unfamiliar repo (50+ files) -> start with `--format tree`**:
   ```bash
   python3 scripts/extract_skeleton.py . --format tree --stats
   ```
   Emits a 1-line-per-file symbol map ranked by architectural importance (models/routes/configs first, services second, tests last).
2. **Targeted domain exploration -> use `--focus <keywords>`**:
   ```bash
   python3 scripts/extract_skeleton.py . --focus auth,billing --format markdown --stats
   ```
   Boosts files matching `<keywords>` in path, framework tag, or symbols to the top within `--max-tokens` (default `12000`).
3. **Detailed signatures & routes -> use `--format markdown` (default)**:
   ```bash
   python3 scripts/extract_skeleton.py src --lang py,ts --stats
   ```
   Inspects full parameter signatures, type annotations, decorators, docstrings, Django `urlpatterns`, FastAPI routes, Next.js App Router URLs, and Tauri Rust commands.
4. **Programmatic pipelines -> use `--format json`**:
   ```bash
   python3 scripts/extract_skeleton.py . --format json --max-tokens 4000
   ```
5. **Read full files ONLY for targeted edits**: Never read whole modules for discovery—read only the specific line ranges you need to modify after Hydrogen locates them.

## Reference Flags

- `--format {markdown,json,tree}` (default `markdown`)
- `--focus <kw1,kw2>`: Boost matching files to top priority
- `--max-tokens <int>` (default `12000`): Hard output token budget with omitted-directory hints
- `--max-files <int>` (default `150`): Cap files parsed per run
- `--lang <py,ts,rs,...>`: Filter by language extension or alias
- `--no-gitignore`: Include gitignored files
- `--local-cache` / `--no-cache`: Control incremental `(mtime_ns, size, sha256)` cache (stored in OS temp dir by default)
- `--stats`: Print token savings and cache hits/misses to `stderr`
- `--version`: Print installed Hydrogen version
