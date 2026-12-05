# Repository Implementation Audit (Baseline `v1.0.0` / `642fbd2`)

## 1. Existing Features
- **Structural skeleton extraction**:
  - Python (`.py`) via `ast`: module-level constants, `__all__`, classes (bases, nested classes, typed attributes, assignments truncated at 70 chars), `def`/`async def` signatures, decorators, first-line docstrings, and Django `urlpatterns`.
  - TypeScript / JavaScript (`.ts`, `.tsx`, `.js`, `.jsx`) via lexical scanner: exported interfaces, types, enums, classes, functions, and arrow functions with nested-brace and generic awareness.
  - Rust (`.rs`) via lexical scanner: structs, enums, traits, `impl` blocks, `pub fn`/`pub async fn`, `pub type`/`const`/`static`, and `#[tauri::command]` / `#[derive(...)]`.
- **Framework detection**: Django Models, DRF Serializers, Django URLs, FastAPI Routes, Next.js App Router path resolution, and Tauri Commands.
- **Traversal & filtering**: `.gitignore` parser (nested `.gitignore`, negations `!`, `--no-gitignore`), built-in `IGNORED_DIRS`, `--lang`, `--max-files`.
- **Ranking & budgeting**: Tier 1/2/3 architectural scorer (`score_file`), `--focus` keyword boosting, `--max-tokens` budget with omitted-files summary footer.
- **Incremental cache & output formats**: `(mtime_ns, raw_size, sha256)` cache in OS temp dir (or `--local-cache`, `--no-cache`), `--format markdown|json|tree`, `--stats`.
- **v2 Part A capabilities (`642fbd2`)**: `--symbol` surgical slicing with line ranges, `--deps` local import & BFS blast-radius graph, and `--changed` Git-aware ranking.

## 2. Existing Architecture
- Monolithic ~3,700-line single file (`scripts/extract_skeleton.py`) containing all parsers, cache logic, scorer, dependency graph, symbol slicer, formatters, and CLI.
- Thin wrapper package (`src/hydrogen/`) dynamically loading `scripts/extract_skeleton.py` from source or `hydrogen._vendor` in built wheels.
- 30 passing `unittest` tests across 6 test modules (`tests/test_phase1_core.py` through `tests/test_v2_part_a.py`).

## 3. Missing Features (Context Diet 2.0 Scope)
- Canonical `context-diet` / `context_diet` product identity across package, CLI, Skill, CI, and docs.
- Modular `src/context_diet/` package architecture (`core/`, `models.py`, `adapters/`).
- Deterministic task-aware context selection (`--task "..."`) with explainable scoring signals.
- Context Pack builder and versioned machine-readable manifest explaining selections, omissions, scores, signals, line ranges, and warnings.
- Security boundaries: symlink/path-traversal containment, binary file detection, oversized-file limits, and non-code secret file exclusion (`.env*`, keys, certs, credentials).
- Optional MCP stdio server adapter (`context-diet[mcp]`) exposing 6 core tools.
- Reproducible multi-language benchmark suite (Django, TypeScript/Next.js, Rust/Tauri), demo script, and complete contributor/security documentation.

## 4. Technical Debt & Bugs Identified
- **Duplicate `_CandidateRecord` class** in `scripts/extract_skeleton.py` (defined twice at lines ~1879 and ~2130).
- **Monolithic module coupling**: Parsers, traversal, cache, ranking, formatting, and CLI are tightly coupled in one file, making reuse from an MCP server or Python API difficult.
- **Security boundary gaps**: No explicit symlink escape check (`resolve().relative_to(root)`), no binary file null-byte guard, no max file byte limit, and no explicit sensitive-file exclusion for `--no-gitignore` runs on `.env*`/key files.
- **Token estimation phrasing**: Docs and outputs should explicitly note `len(text) // 4` is an estimate, not exact model tokenization.

## 5. Risks & Preservation Requirements
- Preserve standalone execution of `scripts/extract_skeleton.py` without `pip install` or `PYTHONPATH`.
- Preserve backward compatibility for all existing CLI flags (`--format`, `--focus`, `--max-tokens`, `--max-files`, `--lang`, `--no-gitignore`, `--local-cache`, `--no-cache`, `--stats`, `--symbol`, `--deps`, `--changed`) and all 30 existing tests.
- Provide a clean, non-breaking deprecation alias for `hydrogen` users.
