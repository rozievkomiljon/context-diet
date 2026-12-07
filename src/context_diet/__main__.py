"""Module entrypoint supporting `python -m context_diet`."""

from __future__ import annotations

from context_diet.adapters.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
