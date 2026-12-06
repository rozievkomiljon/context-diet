"""Surgical symbol slicing across Python, TypeScript/JavaScript, and Rust."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TextIO

from context_diet.core.parsers.python import slice_python_symbols
from context_diet.core.parsers.rust import slice_rust_symbols
from context_diet.core.parsers.typescript import slice_ts_js_symbols
from context_diet.core.scanner import is_within_root, iter_source_files
from context_diet.models import (
    LANG_BY_EXT,
    MAX_FILE_BYTES,
    PYTHON_EXTENSIONS,
    RUST_EXTENSIONS,
    TS_JS_EXTENSIONS,
    SymbolMatch,
)


def slice_symbols_in_file(
    file_path: Path,
    rel_path: str,
    query: str,
) -> list[SymbolMatch]:
    """Read a single file safely and slice any symbols matching query."""
    try:
        if file_path.stat().st_size > MAX_FILE_BYTES:
            return []
        source = file_path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []

    if "\x00" in source:
        return []

    ext = file_path.suffix.lower()
    if ext in PYTHON_EXTENSIONS:
        return slice_python_symbols(source, rel_path, query)
    if ext in TS_JS_EXTENSIONS:
        lang = LANG_BY_EXT.get(ext, "ts")
        return slice_ts_js_symbols(source, rel_path, lang, query)
    if ext in RUST_EXTENSIONS:
        return slice_rust_symbols(source, rel_path, query)
    return []


def collect_symbol_matches(
    target: Path,
    symbol_query: str,
    *,
    respect_gitignore: bool = True,
    allowed_extensions: frozenset[str] | None = None,
) -> list[SymbolMatch]:
    """Collect matching SymbolMatch objects across target."""
    root_real = (target.parent if target.is_file() else target).resolve()
    matches: list[SymbolMatch] = []
    for fpath, rel_path in iter_source_files(
        target,
        allowed_extensions,
        respect_gitignore=respect_gitignore,
    ):
        if not is_within_root(fpath, root_real):
            continue
        matches.extend(slice_symbols_in_file(fpath, rel_path, symbol_query))
    return matches


def run_symbol_slice(
    target: Path,
    symbol_query: str,
    *,
    output_format: str = "markdown",
    respect_gitignore: bool = True,
    allowed_extensions: frozenset[str] | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Locate and emit complete implementations for matching symbols."""
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    display_root = target.as_posix() if target.as_posix() != "." else "."

    all_matches = collect_symbol_matches(
        target,
        symbol_query,
        respect_gitignore=respect_gitignore,
        allowed_extensions=allowed_extensions,
    )

    if not all_matches:
        stderr.write(
            f"[Context Diet] Symbol '{symbol_query}' not found in '{display_root}'.\n"
        )
        return 1

    if output_format == "json":
        payload = {
            "meta": {
                "root": display_root,
                "format": "json",
                "symbol": symbol_query,
                "matches_count": len(all_matches),
            },
            "matches": [
                {
                    "path": m.rel_path,
                    "language": m.lang,
                    "symbol": m.symbol,
                    "start_line": m.start_line,
                    "end_line": m.end_line,
                    "line_range": f"L{m.start_line}-L{m.end_line}",
                    "code": m.code,
                }
                for m in all_matches
            ],
        }
        stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    else:
        stdout.write(f"# Context Diet Symbol Slice: `{symbol_query}`\n")
        for m in all_matches:
            stdout.write(
                f"\n## `{m.rel_path}` (`L{m.start_line}-L{m.end_line}`)\n"
                f"```{m.lang}\n{m.code}\n```\n"
            )
    return 0
