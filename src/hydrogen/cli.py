"""CLI entrypoint for the hydrogen / context-diet package."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType


def _load_core_module() -> ModuleType:
    """Load the core extractor from repo scripts/ or the packaged _vendor module."""
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "extract_skeleton.py"
    if script_path.is_file():
        mod_name = "hydrogen._script_core"
        if mod_name in sys.modules:
            return sys.modules[mod_name]
        spec = importlib.util.spec_from_file_location(mod_name, script_path)
        if spec is not None and spec.loader is not None:
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)
            return module

    from hydrogen._vendor import extract_skeleton  # type: ignore[import-not-found]

    return extract_skeleton


def main(argv: list[str] | None = None) -> int:
    """Delegate CLI execution to the zero-dependency Hydrogen core."""
    core = _load_core_module()
    return int(core.main(argv, prog="hydrogen"))
