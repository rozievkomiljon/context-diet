#!/usr/bin/env python3
"""Context Diet: Zero-dependency standalone entrypoint and compatibility re-exports."""

from __future__ import annotations

import sys
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parents[1] / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from context_diet.adapters.cli import build_parser, main, parse_lang_filter  # noqa: E402
from context_diet.core.dependencies import (  # noqa: E402
    build_dependency_graph,
    compute_blast_radius,
    detect_git_changed_files,
    run_deps_analysis,
)
from context_diet.core.pack import run_extraction  # noqa: E402
from context_diet.core.parsers.python import (  # noqa: E402
    extract_python_skeleton,
    extract_python_skeleton_with_tags,
)
from context_diet.core.parsers.rust import (  # noqa: E402
    extract_rust_skeleton,
    extract_rust_skeleton_with_tags,
)
from context_diet.core.parsers.typescript import extract_ts_js_skeleton  # noqa: E402
from context_diet.core.ranking import (  # noqa: E402
    parse_focus_keywords,
    score_file,
    score_file_explained,
)
from context_diet.core.scanner import (  # noqa: E402
    GitIgnoreMatcher,
    GitIgnoreRule,
    resolve_cache_path as _resolve_cache_path,
)
from context_diet.core.symbols import run_symbol_slice, slice_symbols_in_file  # noqa: E402
from context_diet.models import MAX_PREVIEW_LEN, VERSION  # noqa: E402

__all__ = [
    "GitIgnoreMatcher",
    "GitIgnoreRule",
    "MAX_PREVIEW_LEN",
    "VERSION",
    "_resolve_cache_path",
    "build_dependency_graph",
    "build_parser",
    "compute_blast_radius",
    "detect_git_changed_files",
    "extract_python_skeleton",
    "extract_python_skeleton_with_tags",
    "extract_rust_skeleton",
    "extract_rust_skeleton_with_tags",
    "extract_ts_js_skeleton",
    "main",
    "parse_focus_keywords",
    "parse_lang_filter",
    "run_deps_analysis",
    "run_extraction",
    "run_symbol_slice",
    "score_file",
    "score_file_explained",
    "slice_symbols_in_file",
]

if __name__ == "__main__":
    raise SystemExit(main(prog="extract_skeleton.py"))
