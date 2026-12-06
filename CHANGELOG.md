# Changelog

All notable changes to **Context Diet** are documented in this file.

## [2.0.0] — Unreleased (`feat/context-diet-2-platform`)

### Added
- **Canonical Context Diet Identity**: Standardized Python package (`src/context_diet/`), CLI (`context-diet`), MCP server (`context-diet-mcp`), and Agent Skill (`name: context-diet`), with a deprecated compatibility alias for `hydrogen`.
- **Task-Aware Context Selection (`--task`) & Context Pack Builder**: Deterministic lexical, structural, framework, dependency-neighbor, and related-test ranking (`build_context_pack`, `score_file_explained`).
- **Versioned Machine-Readable Manifest (`--manifest`)**: Explains every selected and omitted file, explicit `RankSignal` deltas, verified line ranges, heuristic token budget metadata (`chars_div_4`), and scanner warnings.
- **Surgical Symbol Slicing (`--symbol`)**: Extracts complete symbol or `Class.method` implementations with `L{start}-L{end}` ranges across Python, TypeScript/JavaScript, and Rust.
- **Dependency Blast-Radius Graph (`--deps`)**: Resolves local Python, TS/JS, and Rust imports and computes BFS reverse-dependency depths (`imported_by`).
- **Git-Aware Context (`--changed`)**: Boosts Git-modified files and their 1-hop reverse dependents.
- **Security Boundary Guards**: Symlink/path-traversal containment inside repository root, non-code secret file exclusion (`.env*`, keys, certs, credentials), NUL-byte binary guard, and 1 MB file size limit.
- **Optional MCP Stdio Server (`context-diet[mcp]`)**: Exposes `analyze_repository`, `build_context_pack`, `get_symbol_context`, `get_dependencies`, `get_change_impact`, and `explain_selection`.
- **Reproducible Benchmarks & Demo**: Added `benchmarks/run_benchmarks.py` with Python/Django, TypeScript/Next.js, and Rust/Tauri fixtures, `examples/demo.py`, and full docs (`docs/architecture.md`, `docs/mcp.md`, `docs/benchmarks.md`, `CONTRIBUTING.md`, `SECURITY.md`).

## [1.0.0] — 2026-12-05

- Initial stable release featuring Python AST, TS/JS, and Rust skeleton extraction, Django/FastAPI/Next.js/Tauri detection, `.gitignore` support, incremental SHA-256 cache, `markdown`/`json`/`tree` formats, and GitHub Actions CI.
