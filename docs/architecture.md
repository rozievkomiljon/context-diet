# Context Diet Architecture (`v2.0.0`)

Context Diet is structured as a layered, local-first context intelligence engine with zero third-party runtime dependencies in its core.

## Package Layout

```text
src/context_diet/
├── __init__.py                 # Package version ("2.0.0")
├── __main__.py                 # `python -m context_diet` entrypoint
├── models.py                   # Core dataclasses (CandidateRecord, RankSignal, Manifest, ContextPack, ...)
├── core/
│   ├── parsers/
│   │   ├── python.py           # AST skeleton, Django/DRF/FastAPI tags, imports, symbol slicer
│   │   ├── typescript.py       # Lexical TS/JS skeleton, Next.js route tags, imports, symbol slicer
│   │   └── rust.py             # Lexical Rust skeleton, Tauri command tags, imports, symbol slicer
│   ├── scanner.py              # .gitignore matcher, security boundary guards, incremental SHA-256 cache
│   ├── symbols.py              # Unified surgical symbol slicing (`--symbol`)
│   ├── dependencies.py         # Local import resolution, BFS blast radius (`--deps`), Git changes (`--changed`)
│   ├── ranking.py              # Deterministic explainable scoring (`score_file_explained`, `--task`)
│   ├── budget.py               # Token estimation (`len(text) // 4` heuristic) and budget slicing
│   ├── manifest.py             # Versioned machine-readable Manifest (`schema_version = "2.0"`)
│   └── pack.py                 # ContextPack builder (`build_context_pack`, `explain_selection`, `run_extraction`)
└── adapters/
    ├── cli.py                  # `context-diet` CLI adapter
    └── mcp_server.py           # Optional `stdio` MCP server (`pip install "context-diet[mcp]"`)

scripts/extract_skeleton.py     # Zero-install standalone runner & backward-compatibility re-exports
src/hydrogen/                   # Deprecated compatibility alias forwarding to `context_diet`
```

## Execution Pipeline

1. **Discovery & Security Filtering (`core/scanner.py`)**:
   - Walks the repository without following symlinks outside `root.resolve()`.
   - Evaluates root and nested `.gitignore` rules (including `!` negations) and built-in `IGNORED_DIRS`.
   - Excludes common non-code secret files (`.env*`, `*.pem`, `*.key`, `credentials.json`, SSH keys) and flags oversized (`> 1 MB`) or NUL-byte binary files with explicit `ScannerWarning` entries.
2. **Single-File Parsing & Incremental Cache (`core/parsers/*`, `core/scanner.py`)**:
   - Processes one file at a time so full source bodies are never retained simultaneously in memory.
   - Caches parsed skeletons, tags, raw imports, and verified symbol line ranges in the OS temp directory using `(mtime_ns, raw_size, sha256)` validation and atomic `os.replace` writes.
3. **Import Graph & Git Change Analysis (`core/dependencies.py`)**:
   - Resolves local Python, TS/JS, and Rust imports into a repo-relative adjacency graph and computes shortest-depth BFS reverse dependencies (`imported_by`).
   - Optionally inspects `git status --porcelain -uall` (or `HEAD` diff when clean) to detect modified files and their 1-hop reverse dependents.
4. **Explainable Ranking & Relationship Expansion (`core/ranking.py`)**:
   - Scores every file via explicit `RankSignal` deltas (architectural tier, `--focus`, `--task` path/symbol/framework matches, Git change status, dependency neighbors, and related tests).
5. **Budgeting & Manifest (`core/budget.py`, `core/manifest.py`, `core/pack.py`)**:
   - Emits ranked items strictly in priority order within `--max-tokens` (always guaranteeing at least the top-1 non-empty file) and builds a versioned `Manifest` recording every selected and omitted file, its signals, line ranges, and scanner warnings.
