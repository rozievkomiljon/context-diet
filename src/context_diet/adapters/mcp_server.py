"""Optional MCP stdio server adapter for Context Diet (`pip install context-diet[mcp]`)."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from context_diet.adapters.cli import parse_lang_filter
from context_diet.core.dependencies import (
    analyze_change_impact,
    compute_blast_radius,
    compute_repo_dependencies,
    resolve_dependency_target,
)
from context_diet.core.pack import build_context_pack, explain_selection
from context_diet.core.symbols import collect_symbol_matches
from context_diet.models import DEFAULT_MAX_FILES, DEFAULT_MAX_TOKENS

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # pragma: no cover - optional dependency / mcp 1.x fallback
    try:
        from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]
    except ImportError:
        MCPServer = None  # type: ignore[assignment,misc]

FastMCP = MCPServer

MAX_ALLOWED_TOKENS = 200_000
MAX_ALLOWED_FILES = 2_000


def _validate_target_path(raw_path: str) -> Path:
    if not raw_path or not raw_path.strip():
        raise ValueError("Parameter 'path' must be a non-empty file or directory path.")
    target = Path(raw_path)
    if not target.exists():
        raise ValueError(f"Target path does not exist: {raw_path}")
    return target


def _clamp_int(value: int, *, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def _error_json(message: str) -> str:
    return json.dumps({"ok": False, "error": message}, indent=2, ensure_ascii=False)


def analyze_repository(
    path: str = ".",
    max_files: int = DEFAULT_MAX_FILES,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    lang: str | None = None,
) -> str:
    """Analyze repository structure and return a concise architecture overview JSON."""
    try:
        target = _validate_target_path(path)
        allowed_exts = parse_lang_filter(lang) if lang else None
        clamped_files = _clamp_int(max_files, low=1, high=MAX_ALLOWED_FILES)
        clamped_tokens = _clamp_int(max_tokens, low=1, high=MAX_ALLOWED_TOKENS)

        pack, _, _, _, _, _ = build_context_pack(
            target,
            max_files=clamped_files,
            max_tokens=clamped_tokens,
            output_format="tree",
            use_cache=True,
            local_cache=False,
            allowed_extensions=allowed_exts,
        )
        payload = {
            "ok": True,
            "root": pack.root,
            "overview_tree": pack.rendered_output,
            "manifest": pack.manifest.to_dict(),
        }
        return json.dumps(payload, indent=2, ensure_ascii=False)
    except (ValueError, OSError) as exc:
        return _error_json(str(exc))


def build_context_pack_tool(
    path: str = ".",
    task: str = "",
    max_tokens: int = 6000,
    max_files: int = DEFAULT_MAX_FILES,
    lang: str | None = None,
    changed_only_boost: bool = False,
) -> str:
    """Build a task-relevant context pack and versioned manifest."""
    try:
        target = _validate_target_path(path)
        if not task or not task.strip():
            raise ValueError("Parameter 'task' must be a non-empty task description.")
        allowed_exts = parse_lang_filter(lang) if lang else None
        clamped_files = _clamp_int(max_files, low=1, high=MAX_ALLOWED_FILES)
        clamped_tokens = _clamp_int(max_tokens, low=1, high=MAX_ALLOWED_TOKENS)

        pack, _, _, _, _, _ = build_context_pack(
            target,
            task=task.strip(),
            max_files=clamped_files,
            max_tokens=clamped_tokens,
            output_format="json",
            use_cache=True,
            local_cache=False,
            changed_only_boost=changed_only_boost,
            include_manifest=True,
            allowed_extensions=allowed_exts,
        )
        return pack.rendered_output
    except (ValueError, OSError) as exc:
        return _error_json(str(exc))


def get_symbol_context(
    path: str = ".",
    symbol: str = "",
    lang: str | None = None,
) -> str:
    """Retrieve complete source implementation and line range for a symbol or Class.method."""
    try:
        target = _validate_target_path(path)
        if not symbol or not symbol.strip():
            raise ValueError("Parameter 'symbol' must be non-empty.")
        allowed_exts = parse_lang_filter(lang) if lang else None
        matches = collect_symbol_matches(
            target,
            symbol.strip(),
            respect_gitignore=True,
            allowed_extensions=allowed_exts,
        )
        if not matches:
            return _error_json(f"Symbol '{symbol.strip()}' not found in '{path}'.")

        payload = {
            "ok": True,
            "root": target.as_posix() if target.as_posix() != "." else ".",
            "symbol": symbol.strip(),
            "matches_count": len(matches),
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
                for m in matches
            ],
        }
        return json.dumps(payload, indent=2, ensure_ascii=False)
    except (ValueError, OSError) as exc:
        return _error_json(str(exc))


def get_dependencies(
    path: str = ".",
    target_file: str | None = None,
    lang: str | None = None,
) -> str:
    """Return direct imports and transitive reverse-dependency blast radius."""
    try:
        target = _validate_target_path(path)
        allowed_exts = parse_lang_filter(lang) if lang else None
        discovered, depends_on, direct_reverse = compute_repo_dependencies(
            target,
            respect_gitignore=True,
            use_cache=True,
            local_cache=False,
            allowed_extensions=allowed_exts,
        )
        known_files = {rel for rel, _ in discovered}
        display_root = target.as_posix() if target.as_posix() != "." else "."

        if target_file:
            norm_target = resolve_dependency_target(target, target_file, known_files)
            if norm_target is None:
                return _error_json(
                    f"Dependency target '{target_file}' not found inside '{display_root}'."
                )
            payload = {
                "ok": True,
                "root": display_root,
                "target": norm_target,
                "depends_on": depends_on.get(norm_target, []),
                "imported_by": compute_blast_radius(norm_target, direct_reverse),
            }
            return json.dumps(payload, indent=2, ensure_ascii=False)

        entries = []
        for rel_path in sorted(known_files):
            direct = depends_on.get(rel_path, [])
            blast = compute_blast_radius(rel_path, direct_reverse)
            if direct or blast:
                entries.append({
                    "path": rel_path,
                    "depends_on": direct,
                    "imported_by": blast,
                })
        entries.sort(key=lambda e: (-len(e["imported_by"]), -len(e["depends_on"]), e["path"]))
        return json.dumps(
            {"ok": True, "root": display_root, "dependencies": entries},
            indent=2,
            ensure_ascii=False,
        )
    except (ValueError, OSError) as exc:
        return _error_json(str(exc))


def get_change_impact(
    path: str = ".",
    lang: str | None = None,
) -> str:
    """Explain the impact of Git-changed files and their reverse-dependency blast radius."""
    try:
        target = _validate_target_path(path)
        allowed_exts = parse_lang_filter(lang) if lang else None
        report = analyze_change_impact(
            target,
            respect_gitignore=True,
            use_cache=True,
            local_cache=False,
            allowed_extensions=allowed_exts,
        )
        return json.dumps({"ok": True, **report}, indent=2, ensure_ascii=False)
    except (ValueError, OSError) as exc:
        return _error_json(str(exc))


def explain_selection_tool(
    path: str = ".",
    task: str | None = None,
    paths: list[str] | None = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    max_files: int = DEFAULT_MAX_FILES,
    changed_only_boost: bool = False,
) -> str:
    """Explain why specific files or symbols were selected or omitted."""
    try:
        target = _validate_target_path(path)
        clamped_files = _clamp_int(max_files, low=1, high=MAX_ALLOWED_FILES)
        clamped_tokens = _clamp_int(max_tokens, low=1, high=MAX_ALLOWED_TOKENS)
        manifest_dict = explain_selection(
            target,
            task=task,
            paths=paths,
            max_files=clamped_files,
            max_tokens=clamped_tokens,
            changed_only_boost=changed_only_boost,
            use_cache=True,
            local_cache=False,
        )
        return json.dumps({"ok": True, "manifest": manifest_dict}, indent=2, ensure_ascii=False)
    except (ValueError, OSError) as exc:
        return _error_json(str(exc))


TOOL_SPECS: tuple[tuple[str, Callable[..., str]], ...] = (
    ("analyze_repository", analyze_repository),
    ("build_context_pack", build_context_pack_tool),
    ("get_symbol_context", get_symbol_context),
    ("get_dependencies", get_dependencies),
    ("get_change_impact", get_change_impact),
    ("explain_selection", explain_selection_tool),
)


def create_mcp_server(server_factory: Any = None) -> Any:
    """Create and configure the `context-diet` MCP server (supports mcp 2.x and 1.x)."""
    factory = server_factory if server_factory is not None else FastMCP
    if factory is None:
        raise RuntimeError(
            "Optional dependency 'mcp' is not installed. "
            'Install it with: pip install "context-diet[mcp]"'
        )
    server = factory("context-diet")
    for tool_name, fn in TOOL_SPECS:
        server.tool(name=tool_name)(fn)
    return server


def main() -> int:
    """Start the Context Diet MCP server over stdio transport."""
    try:
        server = create_mcp_server()
    except RuntimeError as exc:
        sys.stderr.write(f"[Context Diet] Error: {exc}\n")
        return 1
    server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
