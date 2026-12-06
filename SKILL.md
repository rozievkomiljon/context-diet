---
name: context-diet
description: Local-first AST, dependency graph, and task-aware context intelligence for Python, TypeScript, JavaScript, and Rust. Run before reading full source files to give AI coding agents the right code context instead of the whole codebase.
---

# Context Diet — Agent Skill Guide

Use **Context Diet** before reading multiple full source files. It runs completely locally with zero core dependencies (`scripts/extract_skeleton.py` or `context-diet` CLI) and optionally exposes an MCP stdio server (`context-diet-mcp`).

## Installation

- **Project Skill (zero dependencies)**:
  ```bash
  git clone https://github.com/rozievkomiljon/context-diet.git .agent/skills/context-diet
  ```
- **Global CLI (`context-diet`)**:
  ```bash
  uv tool install git+https://github.com/rozievkomiljon/context-diet.git
  # or with MCP support:
  pip install "context-diet[mcp] @ git+https://github.com/rozievkomiljon/context-diet.git"
  ```

## Recommended Task-Aware Workflows

1. **Task-oriented discovery (preferred when you have a concrete user task)**:
   ```bash
   python3 scripts/extract_skeleton.py . --task "Add password reset to Django app" --max-tokens 6000 --stats
   ```
   Use `--format json` when you want the versioned manifest explaining selection scores, signals, line ranges, and omissions.
2. **Macro repository map (for large unfamiliar repos)**:
   ```bash
   python3 scripts/extract_skeleton.py . --format tree --stats
   ```
3. **Surgical symbol reading (`--symbol`) instead of reading whole files**:
   ```bash
   python3 scripts/extract_skeleton.py . --symbol TestSession.calculate_band
   ```
4. **Impact & Git-change analysis (`--deps` and `--changed`)**:
   ```bash
   python3 scripts/extract_skeleton.py . --deps apps/exams/models.py
   python3 scripts/extract_skeleton.py . --changed --stats
   ```
5. **Read full files ONLY for targeted edits**: Inspect only the exact line ranges located by Context Diet.

## Safe Usage & Privacy Guarantees

- Respects `.gitignore`, skips symlinks escaping the repository root, skips binary/oversized files (`> 1 MB`), and excludes `.env*`, key, certificate, and credential files.
- Incremental cache defaults to the OS temp directory so target repositories stay clean.
- Token counts (`len(text) // 4`) are heuristic estimates, not exact model token counts.

## Troubleshooting

- **`Unknown language filter`**: Use supported aliases (`py`, `python`, `ts`, `tsx`, `typescript`, `js`, `jsx`, `javascript`, `rs`, `rust`).
- **Missing symbol (`exit 1`)**: Check exact spelling or omit the class prefix (`--symbol method_name`) or run `--format tree` first.
- **`not inside a Git repository`**: `--changed` falls back cleanly with a warning; omit `--changed` outside Git repos.
- **MCP server missing `mcp`**: Install `pip install "context-diet[mcp]"` (the CLI and `scripts/extract_skeleton.py` always work without it).
