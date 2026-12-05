---
name: hydrogen
description: Extract a compact, framework-aware AST and structural skeleton of Python, TypeScript, JavaScript, and Rust codebases before reading full files to dramatically cut token usage.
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

Filter to specific languages with `--lang` when targeting backend, frontend, or native Tauri/Rust layers:

```bash
python3 scripts/extract_skeleton.py . --lang py,ts --stats
python3 scripts/extract_skeleton.py src-tauri --lang rs --stats
```

## Workflow for AI Agents (Antigravity, Claude Code, Cursor, OpenCode)

1. **Map the codebase first**: Run `python3 scripts/extract_skeleton.py . --stats` (or narrow with `--lang` / a directory path).
2. **Use framework annotations immediately**: Hydrogen automatically tags files in their Markdown headers when framework patterns are detected:
   - `[Django Models]` — `models.Model` subclasses
   - `[DRF Serializers]` — `Serializer` / `ModelSerializer` subclasses
   - `[Django URLs]` — `urlpatterns` route mappings (`path(...)`, `re_path(...)`) extracted cleanly
   - `[FastAPI Routes]` — `@app.<method>(...)` and `@router.<method>(...)` endpoints
   - `[Next.js Page: /...]`, `[Next.js API Route: /...]`, `[Next.js Layout: /...]`, `[Next.js Loading: /...]`, `[Next.js Error: /...]`, `[Next.js Middleware]` — resolved App Router URL paths (ignoring route groups such as `(auth)`)
   - `[Tauri Commands]` — Rust `#[tauri::command]` functions
3. **Inspect selectively**: Only read full source files when you need to inspect or edit implementation details inside a specific function or block.
4. **Check `stderr` stats**: Review the `--stats` summary (`Files`, `Raw tokens`, `Diet tokens`, `Saved %`) to verify compression.

## CLI Options

- `path` (optional positional argument, default `.`): Directory or single file to scan.
- `--lang <langs>` (optional): Comma-separated extensions or aliases (`py`, `python`, `ts`, `tsx`, `typescript`, `js`, `jsx`, `javascript`, `rs`, `rust`).
- `--max-files <int>` (default `150`): Cap the number of source files processed.
- `--stats`: Print file count, estimated raw tokens (`raw_chars // 4`), diet tokens (`diet_chars // 4`), and percentage saved to `stderr` while keeping `stdout` pure Markdown.

## Notes & Guarantees

- **Zero dependencies**: Uses Python 3.10+ standard library only.
- **Automatic pruning**: Ignores `.git`, `node_modules`, `.venv`, `venv`, `dist`, `build`, `__pycache__`, `migrations`, `target`, and hidden dot-directories.
- **Fault-tolerant**: Broken files with `SyntaxError` or encoding errors emit an inline comment and never abort the scan.
