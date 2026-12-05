---
name: context-diet
description: Zero-dependency AST, dependency graph, and structural context extractor for Python, TypeScript, JavaScript, and Rust. Run before reading full source files to give AI agents the right code context instead of the whole codebase.
---

# Context Diet — Structural Context Intelligence Skill

Run **Context Diet** before opening or reading multiple full source files. Works standalone via `scripts/extract_skeleton.py` (Python 3.10+ stdlib only) or via the `context-diet` CLI.

## Agent Decision Rules

1. **Large or unfamiliar repo -> start with `--format tree`**:
   ```bash
   python3 scripts/extract_skeleton.py . --format tree --stats
   ```
   Emits a 1-line-per-file symbol map ranked by architectural importance (models/routes/configs first, services second, tests last).
2. **Targeted domain exploration -> use `--focus <keywords>`**:
   ```bash
   python3 scripts/extract_skeleton.py . --focus auth,billing --format markdown --stats
   ```
   Boosts files matching `<keywords>` in path, framework tag, or symbols to the top within `--max-tokens` (default `12000`).
3. **Surgical symbol inspection -> use `--symbol <name>`**:
   ```bash
   python3 scripts/extract_skeleton.py . --symbol TestSession.calculate_band
   ```
   Slices the exact implementation and line range without reading the rest of the file.
4. **Impact & Git-change analysis -> use `--deps` and `--changed`**:
   ```bash
   python3 scripts/extract_skeleton.py . --deps path/to/file.py
   python3 scripts/extract_skeleton.py . --changed --stats
   ```
5. **Read full files ONLY for targeted edits**: Never read whole modules for discovery—read only the specific line ranges you need to modify after Context Diet locates them.

## Reference Flags

- `--format {markdown,json,tree}` (default `markdown`)
- `--focus <kw1,kw2>`: Boost matching files to top priority
- `--symbol <name>`: Slice complete implementation (`fn` or `Class.method`)
- `--deps [file]`: Show local imports and transitive reverse dependencies (`imported_by`)
- `--changed`: Boost Git-modified files and 1-hop reverse dependents
- `--max-tokens <int>` (default `12000`): Hard estimated output token budget
- `--max-files <int>` (default `150`): Cap files parsed per run
- `--lang <py,ts,rs,...>`: Filter by language extension or alias
- `--no-gitignore`: Include gitignored files
- `--local-cache` / `--no-cache`: Control incremental `(mtime_ns, size, sha256)` cache
- `--stats`: Print file count, estimated token metrics, and cache hits/misses to `stderr`
- `--version`: Print installed Context Diet version
