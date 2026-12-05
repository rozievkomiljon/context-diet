"""Module entrypoint supporting `python -m hydrogen`."""

from __future__ import annotations

from hydrogen.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
