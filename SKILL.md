---
name: hydrogen
description: Extract a compact, ranked, framework-aware AST and structural skeleton of Python, TypeScript, JavaScript, and Rust codebases within a strict token budget before reading full files.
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

## Drilling Down in Large Repositories (`--focus` & `--max-tokens`)

Hydrogen automatically ranks architecturally critical files first (models, schemas, serializers, routes/URLs, entrypoints, configs before services/views before tests), respects `.gitignore`, and enforces a `--max-tokens` budget (default `12000`).

When files are omitted due to `--max-tokens` or `--max-files`, Hydrogen appends an **Omitted Files Summary** footer at the end of `stdout` listing the omitted file count, estimated omitted tokens, and top omitted subdirectories. Follow those hints using `--focus` or a subdirectory target:

```bash
# Boost files matching specific domain keywords to the top
python3 scripts/extract_skeleton.py . --focus auth,billing --stats

# Tighten or expand the output token budget
python3 scripts/extract_skeleton.py . --max-tokens 6000 --stats

# Filter to specific languages and target a subdirectory from the omitted summary
python3 scripts/extract_skeleton.py apps/exams --lang py --stats
```

## Workflow for AI Agents (Antigravity, Claude Code, Cursor, OpenCode)

1. **Map the codebase first**: Run `python3 scripts/extract_skeleton.py . --stats`.
2. **Read high-priority files first**: Hydrogen places Tier 1 files (`[Django Models]`, `[DRF Serializers]`, `[Django URLs]`, `[FastAPI Routes]`, `[Tauri Commands]`, `[Next.js API Route: /...]`, `main.*`, `settings.*`) at the top of `stdout`, followed by services/views/pages, and tests last.
3. **Follow `--focus` or omitted-directory hints**: If the Omitted Files Summary footer reports skipped modules you need, re-run with `--focus <keyword>` or pass the specific subdirectory path.
4. **Inspect selectively**: Only read full source files when you need to inspect or edit implementation details inside a specific function or block.

## CLI Options

- `path` (optional positional argument, default `.`): Directory or single file to scan.
- `--max-tokens <int>` (default `12000`): Maximum estimated output tokens (`len(text) // 4`). Always emits at least the top-1 ranked file.
- `--max-files <int>` (default `150`): Cap the number of source files processed.
- `--focus <keywords>`: Comma-separated case-insensitive keywords to boost matching paths, tags, or symbols to the top.
- `--lang <langs>`: Comma-separated extensions or aliases (`py`, `python`, `ts`, `tsx`, `typescript`, `js`, `jsx`, `javascript`, `rs`, `rust`).
- `--no-gitignore`: Include files matched by `.gitignore` rules.
- `--stats`: Print file count, estimated raw tokens (`raw_chars // 4`), diet tokens (`diet_chars // 4`), and percentage saved to `stderr` while keeping `stdout` pure Markdown.

## Notes & Guarantees

- **Zero dependencies**: Uses Python 3.10+ standard library only.
- **Automatic pruning**: Respects `.gitignore` (including nested `.gitignore` and `!` negations) and skips `.git`, `node_modules`, `.venv`, `venv`, `dist`, `build`, `__pycache__`, `migrations`, `target`, and hidden dot-directories.
- **Fault-tolerant**: Broken files with `SyntaxError` or encoding errors emit an inline comment and never abort the scan.
