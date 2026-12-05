---
name: hydrogen
description: Extract a compact, cached, ranked, framework-aware AST and structural skeleton of Python, TypeScript, JavaScript, and Rust codebases in markdown, json, or tree formats before reading full files.
---

# Hydrogen — Structural Context Diet Skill

Use **Hydrogen** before opening or reading multiple full source files in an unfamiliar or large repository.

## Mandatory First Step

Before reading full source files, run the zero-dependency skeleton extractor on the repository root (or target subdirectory):

```bash
python3 scripts/extract_skeleton.py . --stats
```

On Windows environments where `python` is used instead of `python3`:

```bash
python scripts/extract_skeleton.py . --stats
```

## Choosing the Right Output Format (`--format`)

- `--format tree`: **Macro overview for large monorepos (300+ files)** — emits an ultra-compact 1-line-per-file symbol outline (`path [Tags] -> class Foo, def bar(...)`) so you can map an entire codebase in minimal tokens.
- `--format markdown` *(default)*: **Detailed signatures** — emits fenced code blocks with full parameter signatures, type annotations, docstrings, constants, and route tables.
- `--format json`: **Programmatic parsing** — emits a valid JSON object (`meta`, `files`, `omitted`) enforcing `--max-tokens` cleanly without syntax truncation.

```bash
# Ultra-compact tree map for huge repositories
python3 scripts/extract_skeleton.py . --format tree --stats

# Machine-readable JSON output within a strict token budget
python3 scripts/extract_skeleton.py . --format json --max-tokens 4000 --stats
```

## Drilling Down in Large Repositories (`--focus` & `--max-tokens`)

Hydrogen ranks architecturally critical files first (models, schemas, serializers, routes/URLs, entrypoints, configs before services/views before tests), respects `.gitignore`, and enforces `--max-tokens` (default `12000`).

When files are omitted due to `--max-tokens` or `--max-files`, Hydrogen reports the omitted file count, estimated omitted tokens, and top omitted subdirectories. Follow those hints using `--focus` or a subdirectory target:

```bash
# Boost files matching domain keywords to the top
python3 scripts/extract_skeleton.py . --focus auth,billing --stats

# Target a specific subdirectory with language filtering
python3 scripts/extract_skeleton.py apps/exams --lang py --stats
```

## Incremental Caching

Hydrogen caches parsed file skeletons automatically in the OS temp directory (`hydrogen_cache/`) using `(mtime_ns, size, sha256)` validation so target repositories stay clean and repeat scans are near-instant:

- Default: OS temp cache directory (zero repo pollution).
- `--local-cache`: Store cache at `<target>/.hydrogen_cache.json` (automatically excluded from scans).
- `--no-cache`: Bypass cache reads/writes and force a fresh parse.

## CLI Options

- `path` (optional positional argument, default `.`): Directory or single file to scan.
- `--format {markdown,json,tree}` (default `markdown`): Output format.
- `--max-tokens <int>` (default `12000`): Maximum estimated output tokens (`len(text) // 4`). Always emits at least the top-1 ranked file.
- `--max-files <int>` (default `150`): Cap the number of source files processed.
- `--focus <keywords>`: Comma-separated case-insensitive keywords to boost matching paths, tags, or symbols to the top.
- `--lang <langs>`: Comma-separated extensions or aliases (`py`, `python`, `ts`, `tsx`, `typescript`, `js`, `jsx`, `javascript`, `rs`, `rust`).
- `--no-gitignore`: Include files matched by `.gitignore` rules.
- `--local-cache`: Store cache at `<target>/.hydrogen_cache.json`.
- `--no-cache`: Bypass cache reads and writes.
- `--stats`: Print file count, token savings, and cache hit/miss counts to `stderr`.
