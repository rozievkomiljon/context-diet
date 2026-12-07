"""Token estimation and deterministic budget enforcement helpers."""

from __future__ import annotations

from collections import Counter


def estimate_tokens(text: str) -> int:
    """Estimate token count via len(text) // 4 heuristic (not exact tokenization)."""
    return len(text) // 4


def subdir_bucket(rel_path: str) -> str:
    """Return top-level directory bucket (or '.') for omitted-file summary."""
    parts = rel_path.split("/")
    if len(parts) <= 1:
        return "."
    if len(parts) >= 3 and parts[0] in ("src", "apps", "packages"):
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def format_omitted_footer(
    omitted_count: int,
    omitted_tokens: int,
    dir_counts: Counter[str],
) -> str:
    """Format a compact footer summarizing omitted files and top subdirectories."""
    top_dirs = sorted(dir_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    dir_summary = ", ".join(f"`{d}` ({cnt})" for d, cnt in top_dirs)
    lines = [
        "\n---\n",
        f"> **Omitted Files Summary**: {omitted_count} file(s) omitted (~{omitted_tokens} tokens).\n",
    ]
    if dir_summary:
        lines.append(f"> Top omitted directories: {dir_summary}.\n")
    lines.append(
        "> Tip: Re-run with `--focus <keyword>` or target a specific subdirectory.\n"
    )
    return "".join(lines)
