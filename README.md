# Context Diet (`context-diet`)

> **Context Diet** — Give AI coding agents the right code context, not the whole codebase.

Repository: [https://github.com/rozievkomiljon/context-diet](https://github.com/rozievkomiljon/context-diet) · License: MIT

---

## Overview

**Context Diet** is a local-first, deterministic, zero-core-dependency AST and structural code context extractor CLI and Agent Skill (`SKILL.md`). It extracts Python, TypeScript/JavaScript, and Rust code structures, dependency blast-radius graphs, surgical symbol slices, and Git-changed context so AI coding agents inspect only what matters.

## Installation

### Global CLI Install (`context-diet`)

```bash
uv tool install git+https://github.com/rozievkomiljon/context-diet.git
# or
pipx install git+https://github.com/rozievkomiljon/context-diet.git
```

### AI Agent Skill Install (Zero Installation Required)

- **Google Antigravity**: `git clone https://github.com/rozievkomiljon/context-diet.git .agent/skills/context-diet`
- **Claude Code**: `git clone https://github.com/rozievkomiljon/context-diet.git ~/.claude/skills/context-diet`
- **Standalone script**: `python3 scripts/extract_skeleton.py . --stats`

> **Backward Compatibility Notice**: The legacy `hydrogen` CLI command and `hydrogen` Python package remain available as a deprecated compatibility alias forwarding to `context-diet`.

## Quick CLI Examples

```bash
context-diet . --format tree --stats
context-diet . --focus auth,billing --max-tokens 6000 --stats
context-diet . --symbol score_file
context-diet . --deps src/context_diet/adapters/cli.py
context-diet . --changed --stats
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
