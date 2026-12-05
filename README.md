# Hydrogen (`context-diet`)

**Hydrogen** is a zero-dependency AST & structural skeleton extractor CLI and universal AI Agent Skill (`SKILL.md`). It distills Python, TypeScript, and JavaScript codebases into compact Markdown skeletons—stripping implementation bodies while preserving every class, method, signature, type annotation, decorator, constant, interface, and docstring summary.

Repository: `https://github.com/rozievkomiljon/context-diet`

## Why Hydrogen Exists

AI coding agents routinely burn tens of thousands of context tokens just discovering where classes, routes, types, and functions live. Hydrogen puts your repository on a **context diet**:

- **70–90% token reduction** before an agent opens a single full implementation file.
- **Zero third-party dependencies**: Built strictly with the Python 3.10+ standard library (`ast`, `pathlib`, `os`, `sys`, `argparse`).
- **Low-RAM streaming**: Processes and streams files one by one without loading the entire repository into memory.
- **Cross-platform deterministic paths**: Always normalizes paths with `.as_posix()` so Linux, macOS, and Windows produce identical Markdown.
- **Resilient**: Isolates `SyntaxError` and encoding errors to compact inline comments instead of crashing the scan.

## What It Extracts

- **Python (`.py`) via `ast`**:
  - Top-level uppercase constants and `__all__` exports (values truncated cleanly at 70 characters)
  - Classes, base classes, class-level typed attributes, DB fields/assignments, nested classes, and first-line class docstrings
  - Functions & `async def` methods with decorators, full parameter signatures (positional-only `/`, defaults, `*args`, keyword-only, `**kwargs`, type annotations), return types, and first-line docstrings
- **TypeScript / JavaScript (`.ts`, `.tsx`, `.js`, `.jsx`)**:
  - `export interface`, `export type`, `export enum`, `export class` (headers, fields, and method signatures)
  - `export function`, `export async function`, and exported arrow functions (`export const fn = (...) =>`)
  - Handles nested braces, string/template/regex literals, and complex TypeScript generics such as `<T extends Record<string, unknown>>`

## Quick Installation

### Google Antigravity

Clone into your project or global `.agent/skills/hydrogen` directory:

```bash
git clone https://github.com/rozievkomiljon/context-diet.git .agent/skills/hydrogen
```

### Claude Code

Clone into `~/.claude/skills/hydrogen`:

```bash
git clone https://github.com/rozievkomiljon/context-diet.git ~/.claude/skills/hydrogen
```

### Cursor / OpenCode / Standalone CLI

Clone anywhere and point your agent rules or terminal to `scripts/extract_skeleton.py`:

```bash
git clone https://github.com/rozievkomiljon/context-diet.git
```

## CLI Usage

Extract the skeleton of the current repository with compression stats printed to `stderr`:

```bash
python3 scripts/extract_skeleton.py . --stats
```

Scan a specific directory with a custom file limit and save the Markdown map to a file:

```bash
python3 scripts/extract_skeleton.py src --max-files 200 --stats > skeleton.md
```

Run the built-in unit test suite:

```bash
python3 -m unittest discover -s tests -v
```
