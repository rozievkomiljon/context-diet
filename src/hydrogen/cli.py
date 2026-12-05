"""Deprecated CLI wrapper forwarding `hydrogen` invocations to `context_diet`."""

from __future__ import annotations

import sys

from context_diet.adapters.cli import main as _context_diet_main


def main(argv: list[str] | None = None) -> int:
    """Emit a deprecation notice on stderr and delegate to `context-diet`."""
    sys.stderr.write(
        "[Context Diet] Warning: 'hydrogen' is deprecated; use 'context-diet' instead.\n"
    )
    return _context_diet_main(argv, prog="hydrogen")
