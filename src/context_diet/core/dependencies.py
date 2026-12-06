"""Local import graph, BFS blast-radius analyzer, and Git change impact detector."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import deque
from pathlib import Path, PurePosixPath
from typing import Any, TextIO

from context_diet.core.scanner import (
    extract_file_with_cache,
    is_within_root,
    iter_source_files,
    load_cache,
    resolve_cache_path,
    save_cache_atomic,
)
from context_diet.models import PYTHON_EXTENSIONS, RUST_EXTENSIONS, TS_JS_EXTENSIONS


def _resolve_py_import(
    raw_desc: str,
    rel_path: str,
    known_files: set[str],
    py_roots: tuple[str, ...],
) -> list[str]:
    """Resolve a raw Python import descriptor (`py:level:mod[:alias]`) to repo files."""
    parts = raw_desc.split(":", 3)
    if len(parts) < 3:
        return []
    level = int(parts[1])
    mod = parts[2]
    alias = parts[3] if len(parts) > 3 else ""

    resolved: list[str] = []
    mod_parts = [p for p in mod.split(".") if p]

    if level > 0:
        cur_dirs = rel_path.split("/")[:-1]
        up = level - 1
        if up > len(cur_dirs):
            return []
        anchor = cur_dirs[: len(cur_dirs) - up]
        candidates = []
        if mod_parts:
            candidates.append(anchor + mod_parts)
        if alias and alias != "*":
            candidates.append(anchor + mod_parts + [alias])
        for cand_parts in candidates:
            base = "/".join(cand_parts)
            for suffix in (".py", "/__init__.py"):
                p = base + suffix
                if p in known_files and p != rel_path:
                    resolved.append(p)
        return resolved

    candidates = []
    if mod_parts:
        candidates.append(mod_parts)
    if alias and alias != "*":
        candidates.append(mod_parts + [alias])
    for root_prefix in py_roots:
        prefix_parts = [p for p in root_prefix.split("/") if p]
        for cand_parts in candidates:
            base = "/".join(prefix_parts + cand_parts)
            for suffix in (".py", "/__init__.py"):
                p = base + suffix
                if p in known_files and p != rel_path:
                    resolved.append(p)
    return resolved


def _resolve_js_import(
    spec: str,
    rel_path: str,
    known_files: set[str],
) -> list[str]:
    """Resolve a relative or @/ alias TS/JS import specifier to repo files."""
    if spec.startswith(("./", "../")):
        parent = PurePosixPath(rel_path).parent
        norm = os.path.normpath((parent / spec).as_posix()).replace("\\", "/")
        candidate_bases = [norm]
    elif spec.startswith(("@/", "~/")):
        trimmed = spec[2:]
        candidate_bases = [trimmed, f"src/{trimmed}", f"app/{trimmed}"]
    else:
        return []

    exts = ("", ".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js", "/index.jsx")
    for base in candidate_bases:
        clean_base = base.lstrip("./")
        for ext in exts:
            cand = clean_base + ext
            if cand in known_files and cand != rel_path:
                return [cand]
    return []


def _resolve_rs_import(
    raw_desc: str,
    rel_path: str,
    known_files: set[str],
) -> list[str]:
    """Resolve Rust `mod <name>;` or `use crate::...;` to repo-relative .rs files."""
    parts = raw_desc.split(":", 2)
    if len(parts) < 3:
        return []
    kind, target_expr = parts[1], parts[2]
    parent_dir = PurePosixPath(rel_path).parent.as_posix()
    parent_prefix = "" if parent_dir == "." else parent_dir + "/"
    filename = PurePosixPath(rel_path).name
    stem = PurePosixPath(rel_path).stem

    if kind == "mod":
        candidates = []
        if filename in ("lib.rs", "main.rs", "mod.rs"):
            candidates.extend([
                f"{parent_prefix}{target_expr}.rs",
                f"{parent_prefix}{target_expr}/mod.rs",
            ])
        else:
            candidates.extend([
                f"{parent_prefix}{stem}/{target_expr}.rs",
                f"{parent_prefix}{target_expr}.rs",
            ])
        return [c for c in candidates if c in known_files and c != rel_path]

    if kind == "use":
        rel_parts = rel_path.split("/")
        crate_root = ""
        if "src" in rel_parts[:-1]:
            src_idx = len(rel_parts) - 1 - rel_parts[::-1].index("src")
            crate_root = "/".join(rel_parts[: src_idx + 1]) + "/"

        head = target_expr.split("{", 1)[0].split(" as ", 1)[0].strip()
        segs = [s.strip() for s in head.split("::") if s.strip() and s.strip() != "*"]
        resolved: list[str] = []
        for length in range(len(segs), 0, -1):
            sub = "/".join(segs[:length])
            for cand in (f"{crate_root}{sub}.rs", f"{crate_root}{sub}/mod.rs"):
                if cand in known_files and cand != rel_path:
                    resolved.append(cand)
                    return resolved
        return resolved

    return []


def build_dependency_graph(
    discovered_files: list[tuple[str, Path]],
    raw_imports_by_file: dict[str, list[str]],
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Resolve raw imports into (depends_on, direct_reverse) adjacency dicts."""
    known_files = {rel for rel, _ in discovered_files}
    py_roots_list = [""]
    if any(rel.startswith("src/") for rel in known_files):
        py_roots_list.append("src")
    py_roots = tuple(py_roots_list)

    depends_on: dict[str, list[str]] = {}
    direct_reverse: dict[str, set[str]] = {rel: set() for rel in known_files}

    for rel, _ in discovered_files:
        deps_set: set[str] = set()
        ext = PurePosixPath(rel).suffix.lower()
        for raw in raw_imports_by_file.get(rel, ()):
            if ext in PYTHON_EXTENSIONS and raw.startswith("py:"):
                deps_set.update(_resolve_py_import(raw, rel, known_files, py_roots))
            elif ext in TS_JS_EXTENSIONS and raw.startswith("js:"):
                deps_set.update(_resolve_js_import(raw[3:], rel, known_files))
            elif ext in RUST_EXTENSIONS and raw.startswith("rs:"):
                deps_set.update(_resolve_rs_import(raw, rel, known_files))

        sorted_deps = sorted(deps_set)
        depends_on[rel] = sorted_deps
        for dep in sorted_deps:
            direct_reverse.setdefault(dep, set()).add(rel)

    reverse_sorted = {k: sorted(v) for k, v in direct_reverse.items()}
    return depends_on, reverse_sorted


def compute_blast_radius(
    target_file: str,
    direct_reverse: dict[str, list[str]],
) -> list[dict[str, Any]]:
    """Compute BFS reverse-dependency blast radius with shortest depth."""
    results: list[dict[str, Any]] = []
    visited: set[str] = {target_file}
    queue: deque[tuple[str, int]] = deque([(target_file, 0)])

    while queue:
        current, depth = queue.popleft()
        for dependent in direct_reverse.get(current, ()):
            if dependent not in visited:
                visited.add(dependent)
                results.append({"path": dependent, "depth": depth + 1})
                queue.append((dependent, depth + 1))

    results.sort(key=lambda item: (item["depth"], item["path"]))
    return results


def detect_git_changed_files(
    target: Path,
    known_files: set[str],
    err: TextIO | None = None,
) -> tuple[set[str], str | None]:
    """Detect modified/untracked or latest-commit changed files via git CLI.

    Returns (changed_files_set, optional_warning_message).
    """
    git_cwd = target.parent if target.is_file() else target
    try:
        top_proc = subprocess.run(
            ["git", "-C", str(git_cwd), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        msg = "git executable not available; ignoring --changed."
        if err is not None:
            err.write(f"[Context Diet] Warning: {msg}\n")
        return set(), msg

    if top_proc.returncode != 0 or not top_proc.stdout.strip():
        msg = "not inside a Git repository; ignoring --changed."
        if err is not None:
            err.write(f"[Context Diet] Warning: {msg}\n")
        return set(), msg

    repo_root = Path(top_proc.stdout.strip()).resolve()
    target_root = (target.parent if target.is_file() else target).resolve()

    raw_paths: list[str] = []
    try:
        status_proc = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain", "-uall"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if status_proc.returncode == 0:
            for line in status_proc.stdout.splitlines():
                if len(line) < 4:
                    continue
                entry = line[3:]
                if " -> " in entry:
                    entry = entry.split(" -> ", 1)[1]
                entry = entry.strip().strip('"')
                if entry:
                    raw_paths.append(entry)

        if not raw_paths:
            diff_proc = subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo_root),
                    "diff-tree",
                    "--root",
                    "--no-commit-id",
                    "--name-only",
                    "-r",
                    "HEAD",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if diff_proc.returncode == 0:
                for line in diff_proc.stdout.splitlines():
                    clean = line.strip().strip('"')
                    if clean:
                        raw_paths.append(clean)
    except OSError:
        return set(), None

    changed: set[str] = set()
    for p in raw_paths:
        abs_p = (repo_root / p).resolve()
        try:
            rel_p = abs_p.relative_to(target_root).as_posix()
        except ValueError:
            continue
        if rel_p in known_files:
            changed.add(rel_p)
    return changed, None


def resolve_dependency_target(
    target: Path,
    deps_arg: str,
    known_files: set[str],
) -> str | None:
    """Resolve and validate deps_arg inside target root without permitting traversal outside."""
    norm_target = deps_arg.replace("\\", "/").lstrip("./")
    if norm_target in known_files:
        return norm_target

    base_root = (target.parent if target.is_file() else target).resolve()
    candidate = base_root / deps_arg
    if not is_within_root(candidate, base_root):
        return None
    try:
        rel_cand = candidate.resolve().relative_to(base_root).as_posix()
        if rel_cand in known_files:
            return rel_cand
    except (OSError, ValueError):
        return None
    return None


def compute_repo_dependencies(
    target: Path,
    *,
    respect_gitignore: bool = True,
    use_cache: bool = True,
    local_cache: bool = False,
    allowed_extensions: frozenset[str] | None = None,
) -> tuple[list[tuple[str, Path]], dict[str, list[str]], dict[str, list[str]]]:
    """Compute (discovered_files, depends_on, direct_reverse) for target."""
    discovered = [
        (rel_path, fpath)
        for fpath, rel_path in iter_source_files(
            target,
            allowed_extensions,
            respect_gitignore=respect_gitignore,
        )
    ]
    cache_path = resolve_cache_path(target, local_cache=local_cache)
    cache_entries = load_cache(cache_path) if use_cache else {}
    raw_imports_by_file: dict[str, list[str]] = {}
    cache_dirty = False

    for rel_path, fpath in discovered:
        _, _, _, _, raw_imports, _, _, dirty = extract_file_with_cache(
            fpath,
            rel_path,
            cache_entries,
            use_cache=use_cache,
        )
        raw_imports_by_file[rel_path] = raw_imports
        if dirty:
            cache_dirty = True

    if use_cache and cache_dirty:
        save_cache_atomic(cache_path, cache_entries)

    depends_on, direct_reverse = build_dependency_graph(discovered, raw_imports_by_file)
    return discovered, depends_on, direct_reverse


def analyze_change_impact(
    target: Path,
    *,
    respect_gitignore: bool = True,
    use_cache: bool = True,
    local_cache: bool = False,
    allowed_extensions: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Analyze Git-changed files and their transitive reverse dependency blast radius."""
    discovered, depends_on, direct_reverse = compute_repo_dependencies(
        target,
        respect_gitignore=respect_gitignore,
        use_cache=use_cache,
        local_cache=local_cache,
        allowed_extensions=allowed_extensions,
    )
    known_files = {rel for rel, _ in discovered}
    changed, warning = detect_git_changed_files(target, known_files, None)

    impacted: list[dict[str, Any]] = []
    for ch in sorted(changed):
        impacted.append({
            "path": ch,
            "depends_on": depends_on.get(ch, []),
            "blast_radius": compute_blast_radius(ch, direct_reverse),
        })

    return {
        "root": target.as_posix() if target.as_posix() != "." else ".",
        "changed_files": sorted(changed),
        "impact": impacted,
        "warning": warning,
    }


def run_deps_analysis(
    target: Path,
    deps_arg: str,
    *,
    output_format: str = "markdown",
    respect_gitignore: bool = True,
    use_cache: bool = True,
    local_cache: bool = False,
    allowed_extensions: frozenset[str] | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Build local dependency graph and emit direct + blast-radius dependencies."""
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    display_root = target.as_posix() if target.as_posix() != "." else "."

    discovered, depends_on, direct_reverse = compute_repo_dependencies(
        target,
        respect_gitignore=respect_gitignore,
        use_cache=use_cache,
        local_cache=local_cache,
        allowed_extensions=allowed_extensions,
    )
    known_files = {rel for rel, _ in discovered}

    if deps_arg != "__ALL__":
        norm_target = resolve_dependency_target(target, deps_arg, known_files)
        if norm_target is None:
            stderr.write(
                f"[Context Diet] Error: dependency target '{deps_arg}' not found in scanned files.\n"
            )
            return 1

        direct = depends_on.get(norm_target, [])
        blast = compute_blast_radius(norm_target, direct_reverse)

        if output_format == "json":
            payload = {
                "meta": {
                    "root": display_root,
                    "format": "json",
                    "target": norm_target,
                },
                "target": norm_target,
                "depends_on": direct,
                "imported_by": blast,
            }
            stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        else:
            stdout.write(f"# Context Diet Dependency Graph: `{norm_target}`\n\n")
            stdout.write("## Direct Imports (`depends_on`)\n")
            if direct:
                for dep in direct:
                    stdout.write(f"- `{dep}`\n")
            else:
                stdout.write("- *(none)*\n")
            stdout.write("\n## Reverse Dependencies / Blast Radius (`imported_by`)\n")
            if blast:
                for item in blast:
                    stdout.write(f"- `{item['path']}` (depth {item['depth']})\n")
            else:
                stdout.write("- *(none)*\n")
        return 0

    file_entries: list[dict[str, Any]] = []
    for rel_path in sorted(known_files):
        direct = depends_on.get(rel_path, [])
        blast = compute_blast_radius(rel_path, direct_reverse)
        if direct or blast:
            file_entries.append({
                "path": rel_path,
                "depends_on": direct,
                "imported_by": blast,
            })

    file_entries.sort(
        key=lambda e: (-len(e["imported_by"]), -len(e["depends_on"]), e["path"])
    )

    if output_format == "json":
        payload = {
            "meta": {
                "root": display_root,
                "format": "json",
                "files_count": len(file_entries),
            },
            "dependencies": file_entries,
        }
        stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    else:
        stdout.write(f"# Context Diet Dependency Graph: `{display_root}`\n")
        if not file_entries:
            stdout.write("\n*(No local project imports detected.)*\n")
        for entry in file_entries:
            stdout.write(f"\n## `{entry['path']}`\n")
            deps_str = ", ".join(f"`{d}`" for d in entry["depends_on"]) or "*(none)*"
            rev_str = (
                ", ".join(f"`{b['path']}` (d{b['depth']})" for b in entry["imported_by"])
                or "*(none)*"
            )
            stdout.write(f"- `depends_on`: {deps_str}\n")
            stdout.write(f"- `imported_by`: {rev_str}\n")
    return 0
