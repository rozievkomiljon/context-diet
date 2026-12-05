"""CLI adapter for Context Diet."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from context_diet.core.dependencies import run_deps_analysis
from context_diet.core.pack import run_extraction
from context_diet.core.ranking import parse_focus_keywords
from context_diet.core.symbols import run_symbol_slice
from context_diet.models import (
    DEFAULT_MAX_FILES,
    DEFAULT_MAX_TOKENS,
    LANG_ALIASES,
    VERSION,
)


def parse_lang_filter(raw_lang: str) -> frozenset[str]:
    """Parse --lang comma-separated aliases into a set of extensions."""
    tokens = [tok.strip().lower().lstrip(".") for tok in raw_lang.split(",")]
    if not tokens or any(not tok for tok in tokens):
        raise ValueError(
            "Empty language token in --lang. "
            "Supported: py, python, ts, tsx, typescript, js, jsx, javascript, rs, rust."
        )

    exts: set[str] = set()
    unknown: list[str] = []
    for tok in tokens:
        mapped = LANG_ALIASES.get(tok)
        if mapped is None:
            unknown.append(tok)
        else:
            exts.update(mapped)

    if unknown:
        raise ValueError(
            f"Unknown language filter(s): {', '.join(unknown)}. "
            "Supported: py, python, ts, tsx, typescript, js, jsx, javascript, rs, rust."
        )
    return frozenset(exts)


def build_parser(*, prog: str = "context-diet") -> argparse.ArgumentParser:
    """Create the CLI argument parser for Context Diet."""
    parser = argparse.ArgumentParser(
        prog=prog,
        description="Context Diet: Give AI coding agents the right code context, not the whole codebase.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target file or directory to scan (default: '.').",
    )
    parser.add_argument(
        "--task",
        type=str,
        default=None,
        help="Natural-language task description for task-aware context ranking and pack building.",
    )
    parser.add_argument(
        "--manifest",
        action="store_true",
        help="Include machine-readable selection manifest in JSON output.",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json", "tree"),
        default="markdown",
        help="Output format: markdown (default), json, or tree.",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        default=DEFAULT_MAX_FILES,
        help=f"Maximum number of source files to process (default: {DEFAULT_MAX_FILES}).",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=DEFAULT_MAX_TOKENS,
        help=f"Maximum estimated output tokens to emit (default: {DEFAULT_MAX_TOKENS}).",
    )
    parser.add_argument(
        "--focus",
        type=str,
        default=None,
        help="Comma-separated keywords to boost matching files to the top.",
    )
    parser.add_argument(
        "--lang",
        type=str,
        default=None,
        help="Comma-separated language filters (e.g. py,ts,rs or python,rust).",
    )
    parser.add_argument(
        "--no-gitignore",
        action="store_true",
        help="Do not exclude files matched by .gitignore rules.",
    )
    parser.add_argument(
        "--local-cache",
        action="store_true",
        help="Store incremental cache inside the target directory instead of OS temp dir.",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass cache reads and writes and force a fresh parse.",
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default=None,
        help="Surgically slice complete source code for a matching symbol or Class.method.",
    )
    parser.add_argument(
        "--deps",
        nargs="?",
        const="__ALL__",
        default=None,
        help="Show local import & blast-radius dependency graph (optionally for a target file).",
    )
    parser.add_argument(
        "--changed",
        action="store_true",
        help="Boost Git-changed files and their 1-hop reverse dependents to the top.",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print token estimation and cache statistics to stderr.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"context-diet {VERSION}",
    )
    return parser


def main(argv: list[str] | None = None, *, prog: str = "context-diet") -> int:
    """CLI entrypoint."""
    parser = build_parser(prog=prog)
    args = parser.parse_args(argv)
    target = Path(args.path)
    if not target.exists():
        sys.stderr.write(f"[Context Diet] Error: target '{target.as_posix()}' does not exist.\n")
        return 1

    allowed_extensions: frozenset[str] | None = None
    if args.lang is not None:
        try:
            allowed_extensions = parse_lang_filter(args.lang)
        except ValueError as exc:
            sys.stderr.write(f"[Context Diet] Error: {exc}\n")
            return 2

    if args.symbol is not None:
        return run_symbol_slice(
            target,
            args.symbol,
            output_format=args.format,
            respect_gitignore=not args.no_gitignore,
            allowed_extensions=allowed_extensions,
        )

    if args.deps is not None:
        return run_deps_analysis(
            target,
            args.deps,
            output_format=args.format,
            respect_gitignore=not args.no_gitignore,
            use_cache=not args.no_cache,
            local_cache=args.local_cache,
            allowed_extensions=allowed_extensions,
        )

    run_extraction(
        target,
        task=args.task,
        max_files=max(0, args.max_files),
        max_tokens=max(1, args.max_tokens),
        focus_keywords=parse_focus_keywords(args.focus),
        respect_gitignore=not args.no_gitignore,
        output_format=args.format,
        use_cache=not args.no_cache,
        local_cache=args.local_cache,
        changed_only_boost=args.changed,
        include_manifest=args.manifest,
        show_stats=args.stats,
        allowed_extensions=allowed_extensions,
    )
    return 0
