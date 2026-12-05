---
name: hydrogen
description: Extract a compact AST and structural skeleton of Python, TypeScript, and JavaScript codebases before reading full files to dramatically cut token usage.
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

## Workflow for AI Agents (Antigravity, Claude Code, Cursor, OpenCode)

1. **Map the codebase first**: Run `python3 scripts/extract_skeleton.py . --stats` (or target a specific folder such as `python3 scripts/extract_skeleton.py src --stats`).
2. **Read `stdout` carefully**: Use the emitted Markdown skeleton (classes, methods, typed fields, decorators, docstrings, constants, exported TS/JS interfaces, types, enums, functions, and arrow signatures) to locate the exact files and symbols relevant to the task.
3. **Inspect selectively**: Only read full source files when you need to inspect or edit implementation details inside a specific function or block.
4. **Check `stderr` stats**: Review the `--stats` summary (`Files`, `Raw tokens`, `Diet tokens`, `Saved %`) to verify compression.

## CLI Options

- `path` (optional positional argument, default `.`): Directory or single file to scan.
- `--max-files <int>` (default `150`): Cap the number of source files processed.
- `--stats`: Print file count, estimated raw tokens (`raw_chars // 4`), diet tokens (`diet_chars // 4`), and percentage saved to `stderr` while keeping `stdout` pure Markdown.

## Notes & Guarantees

- **Zero dependencies**: Uses Python 3.10+ standard library only.
- **Automatic pruning**: Ignores `.git`, `node_modules`, `.venv`, `venv`, `dist`, `build`, `__pycache__`, `migrations`, and hidden dot-directories.
- **Fault-tolerant**: Broken files with `SyntaxError` or encoding errors emit an inline comment and never abort the scan.
