#!/usr/bin/env python3
"""Hydrogen: Zero-dependency AST & structural skeleton extractor CLI."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from bisect import bisect_right
from collections import Counter, deque
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, TextIO

IGNORED_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "node_modules",
    ".next",
    ".nuxt",
    "dist",
    "build",
    "venv",
    ".venv",
    "env",
    ".env",
    "migrations",
    "staticfiles",
    "media",
    ".idea",
    ".vscode",
    "target",
    "coverage",
})

PYTHON_EXTENSIONS: frozenset[str] = frozenset({".py"})
TS_JS_EXTENSIONS: frozenset[str] = frozenset({".ts", ".tsx", ".js", ".jsx"})
RUST_EXTENSIONS: frozenset[str] = frozenset({".rs"})
SUPPORTED_EXTENSIONS: frozenset[str] = (
    PYTHON_EXTENSIONS | TS_JS_EXTENSIONS | RUST_EXTENSIONS
)

VERSION = "1.0.0"
DEFAULT_MAX_FILES = 150
DEFAULT_MAX_TOKENS = 12000
PARSER_VERSION = "5"
LOCAL_CACHE_FILENAME = ".hydrogen_cache.json"
VALID_FORMATS: frozenset[str] = frozenset({"markdown", "json", "tree"})

_HIGH_PRIORITY_TAGS: frozenset[str] = frozenset({
    "[Django Models]",
    "[DRF Serializers]",
    "[Django URLs]",
    "[FastAPI Routes]",
    "[Tauri Commands]",
})

_TIER1_EXACT_NAMES: frozenset[str] = frozenset({
    "models.py",
    "model.py",
    "schemas.py",
    "schema.py",
    "serializers.py",
    "serializer.py",
    "urls.py",
    "routes.py",
    "router.py",
    "route.ts",
    "route.tsx",
    "route.js",
    "route.jsx",
    "main.py",
    "manage.py",
    "app.py",
    "wsgi.py",
    "asgi.py",
    "settings.py",
    "config.py",
    "config.ts",
    "config.js",
    "config.rs",
    "settings.ts",
    "index.ts",
    "index.tsx",
    "index.js",
    "main.ts",
    "main.rs",
    "lib.rs",
    "mod.rs",
    "models.rs",
    "schema.rs",
    "types.ts",
})

_TIER2_DIRS_OR_STEMS: frozenset[str] = frozenset({
    "service",
    "services",
    "view",
    "views",
    "controller",
    "controllers",
    "handler",
    "handlers",
    "middleware",
    "hook",
    "hooks",
    "store",
    "stores",
    "page",
    "layout",
    "loading",
    "error",
})

_TIER3_DIRS: frozenset[str] = frozenset({
    "tests",
    "test",
    "__tests__",
    "spec",
    "specs",
    "fixtures",
    "seeds",
    "scripts",
})

_TIER3_TEST_SUFFIXES: tuple[str, ...] = (
    "_test.py",
    "_test.rs",
    "_test.go",
    ".test.ts",
    ".test.tsx",
    ".test.js",
    ".test.jsx",
    ".spec.ts",
    ".spec.tsx",
    ".spec.js",
    ".spec.jsx",
)

MAX_PREVIEW_LEN = 70

LANG_BY_EXT: dict[str, str] = {
    ".py": "python",
    ".ts": "ts",
    ".tsx": "tsx",
    ".js": "js",
    ".jsx": "jsx",
    ".rs": "rust",
}

LANG_ALIASES: dict[str, frozenset[str]] = {
    "py": frozenset({".py"}),
    "python": frozenset({".py"}),
    "ts": frozenset({".ts", ".tsx"}),
    "tsx": frozenset({".tsx"}),
    "typescript": frozenset({".ts", ".tsx"}),
    "js": frozenset({".js", ".jsx"}),
    "jsx": frozenset({".jsx"}),
    "javascript": frozenset({".js", ".jsx"}),
    "rs": frozenset({".rs"}),
    "rust": frozenset({".rs"}),
}

_FASTAPI_ROUTE_METHODS: frozenset[str] = frozenset({
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "options",
    "head",
    "trace",
    "api_route",
    "websocket",
})

_NEXTJS_SPECIAL_STEMS: dict[str, str] = {
    "page": "Next.js Page",
    "layout": "Next.js Layout",
    "route": "Next.js API Route",
    "loading": "Next.js Loading",
    "error": "Next.js Error",
    "middleware": "Next.js Middleware",
}


def _truncate_preview(raw: str, limit: int = MAX_PREVIEW_LEN) -> str:
    """Collapse internal whitespace and truncate value previews cleanly."""
    compact = " ".join(raw.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def _first_docstring_line(node: ast.AST) -> str | None:
    """Return the sanitized first non-empty line of a node's docstring."""
    doc = ast.get_docstring(node, clean=True)  # type: ignore[arg-type]
    if not doc:
        return None
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped.replace('"""', '\\"\\"\\"')
    return None


def _format_single_arg(arg: ast.arg, default: ast.expr | None = None) -> str:
    """Format a single function parameter with optional annotation and default."""
    parts = [arg.arg]
    if arg.annotation is not None:
        parts.append(f": {ast.unparse(arg.annotation)}")
        if default is not None:
            parts.append(f" = {ast.unparse(default)}")
    elif default is not None:
        parts.append(f"={ast.unparse(default)}")
    return "".join(parts)


def _format_arguments(args: ast.arguments) -> str:
    """Format full Python function parameters including posonly, *args, kwonly, **kwargs."""
    params: list[str] = []
    positional = list(args.posonlyargs) + list(args.args)
    no_default_count = len(positional) - len(args.defaults)

    for idx, arg in enumerate(positional):
        default = args.defaults[idx - no_default_count] if idx >= no_default_count else None
        params.append(_format_single_arg(arg, default))
        if args.posonlyargs and idx == len(args.posonlyargs) - 1:
            params.append("/")

    if args.vararg is not None:
        vararg_str = f"*{args.vararg.arg}"
        if args.vararg.annotation is not None:
            vararg_str += f": {ast.unparse(args.vararg.annotation)}"
        params.append(vararg_str)
    elif args.kwonlyargs:
        params.append("*")

    for kw, kw_default in zip(args.kwonlyargs, args.kw_defaults):
        params.append(_format_single_arg(kw, kw_default))

    if args.kwarg is not None:
        kwarg_str = f"**{args.kwarg.arg}"
        if args.kwarg.annotation is not None:
            kwarg_str += f": {ast.unparse(args.kwarg.annotation)}"
        params.append(kwarg_str)

    return ", ".join(params)


def _add_tag(tags: list[str], tag: str) -> None:
    """Append a framework tag if not already present."""
    if tag not in tags:
        tags.append(tag)


def _detect_py_decorator_tags(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    tags: list[str],
) -> None:
    """Detect FastAPI route decorators on a function."""
    for dec in node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        if isinstance(target, ast.Attribute) and target.attr in _FASTAPI_ROUTE_METHODS:
            if isinstance(target.value, ast.Name) and (
                target.value.id in ("app", "router")
                or target.value.id.endswith("_router")
            ):
                _add_tag(tags, "[FastAPI Routes]")


def _detect_py_class_tags(bases: list[str], tags: list[str]) -> None:
    """Detect Django Model and DRF Serializer base classes."""
    for base in bases:
        if base == "models.Model" or base.endswith(".Model") or base in (
            "AbstractUser",
            "AbstractBaseUser",
        ):
            _add_tag(tags, "[Django Models]")
        if base in (
            "Serializer",
            "ModelSerializer",
            "HyperlinkedModelSerializer",
            "ListSerializer",
        ) or base.endswith((
            ".Serializer",
            ".ModelSerializer",
            ".HyperlinkedModelSerializer",
            ".ListSerializer",
        )):
            _add_tag(tags, "[DRF Serializers]")


def _extract_py_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    indent: str,
    lines: list[str],
    tags: list[str] | None = None,
) -> None:
    """Extract a Python function or async function signature and docstring summary."""
    if tags is not None:
        _detect_py_decorator_tags(node, tags)

    for dec in node.decorator_list:
        lines.append(f"{indent}@{ast.unparse(dec)}")

    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    sig = _format_arguments(node.args)
    ret = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    doc_line = _first_docstring_line(node)

    if doc_line is not None:
        lines.append(f"{indent}{prefix}{node.name}({sig}){ret}:")
        lines.append(f'{indent}    """{doc_line}"""')
    else:
        lines.append(f"{indent}{prefix}{node.name}({sig}){ret}: ...")


def _is_exported_constant(name: str) -> bool:
    """Return True if a module-level name is an uppercase constant or __all__."""
    return name == "__all__" or (name.isupper() and any(ch.isalpha() for ch in name))


def _flatten_url_elements(expr: ast.expr) -> list[str]:
    """Flatten list/tuple/concatenation expressions in Django urlpatterns."""
    if isinstance(expr, (ast.List, ast.Tuple)):
        return [ast.unparse(elt) for elt in expr.elts]
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return _flatten_url_elements(expr.left) + _flatten_url_elements(expr.right)
    return [ast.unparse(expr)]


def _extract_django_urlpatterns(
    value: ast.expr,
    lines: list[str],
    *,
    augmented: bool = False,
) -> None:
    """Extract Django urlpatterns entries cleanly without truncation."""
    op = "+=" if augmented else "="
    elements = _flatten_url_elements(value)
    if isinstance(value, (ast.List, ast.Tuple, ast.BinOp)):
        lines.append(f"urlpatterns {op} [")
        for elt in elements:
            lines.append(f"    {elt},")
        lines.append("]")
    else:
        lines.append(f"urlpatterns {op} {ast.unparse(value)}")


def _extract_py_assign(
    node: ast.Assign,
    indent: str,
    lines: list[str],
    *,
    class_scope: bool,
    tags: list[str] | None = None,
) -> None:
    """Extract module-level constants/__all__/urlpatterns or class-level assignments."""
    if not class_scope:
        is_urlpatterns = any(
            isinstance(target, ast.Name) and target.id == "urlpatterns"
            for target in node.targets
        )
        if is_urlpatterns:
            if tags is not None:
                _add_tag(tags, "[Django URLs]")
            _extract_django_urlpatterns(node.value, lines)
            return

        matched = any(
            isinstance(target, ast.Name) and _is_exported_constant(target.id)
            for target in node.targets
        )
        if not matched:
            return

    targets = " = ".join(ast.unparse(t) for t in node.targets)
    preview = _truncate_preview(ast.unparse(node.value))
    lines.append(f"{indent}{targets} = {preview}")


def _extract_py_annassign(
    node: ast.AnnAssign,
    indent: str,
    lines: list[str],
    *,
    class_scope: bool,
    tags: list[str] | None = None,
) -> None:
    """Extract module-level annotated constants/urlpatterns or class-level typed attributes."""
    if not class_scope:
        if isinstance(node.target, ast.Name) and node.target.id == "urlpatterns":
            if node.value is not None:
                if tags is not None:
                    _add_tag(tags, "[Django URLs]")
                _extract_django_urlpatterns(node.value, lines)
            return
        if not (isinstance(node.target, ast.Name) and _is_exported_constant(node.target.id)):
            return

    target = ast.unparse(node.target)
    annotation = ast.unparse(node.annotation)
    if node.value is not None:
        preview = _truncate_preview(ast.unparse(node.value))
        lines.append(f"{indent}{target}: {annotation} = {preview}")
    else:
        lines.append(f"{indent}{target}: {annotation}")


def _extract_py_class(
    node: ast.ClassDef,
    indent: str,
    lines: list[str],
    tags: list[str] | None = None,
) -> None:
    """Extract a Python class, its attributes, methods, and nested classes."""
    for dec in node.decorator_list:
        lines.append(f"{indent}@{ast.unparse(dec)}")

    bases: list[str] = [ast.unparse(b) for b in node.bases]
    if tags is not None:
        _detect_py_class_tags(bases, tags)

    for kw in node.keywords:
        if kw.arg is not None:
            bases.append(f"{kw.arg}={ast.unparse(kw.value)}")
        else:
            bases.append(f"**{ast.unparse(kw.value)}")

    base_clause = f"({', '.join(bases)})" if bases else ""
    lines.append(f"{indent}class {node.name}{base_clause}:")

    inner_indent = indent + "    "
    body_start = len(lines)

    doc_line = _first_docstring_line(node)
    if doc_line is not None:
        lines.append(f'{inner_indent}"""{doc_line}"""')

    for stmt in node.body:
        if isinstance(stmt, ast.AnnAssign):
            _extract_py_annassign(stmt, inner_indent, lines, class_scope=True, tags=tags)
        elif isinstance(stmt, ast.Assign):
            _extract_py_assign(stmt, inner_indent, lines, class_scope=True, tags=tags)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _extract_py_function(stmt, inner_indent, lines, tags=tags)
        elif isinstance(stmt, ast.ClassDef):
            _extract_py_class(stmt, inner_indent, lines, tags=tags)

    if len(lines) == body_start:
        lines.append(f"{inner_indent}...")


def extract_python_skeleton_with_tags(source: str) -> tuple[str, list[str]]:
    """Parse Python source with ast and return (skeleton_text, framework_tags)."""
    tree = ast.parse(source)
    lines: list[str] = []
    tags: list[str] = []

    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            _extract_py_assign(stmt, "", lines, class_scope=False, tags=tags)
        elif isinstance(stmt, ast.AnnAssign):
            _extract_py_annassign(stmt, "", lines, class_scope=False, tags=tags)
        elif isinstance(stmt, ast.AugAssign):
            if isinstance(stmt.target, ast.Name) and stmt.target.id == "urlpatterns":
                _add_tag(tags, "[Django URLs]")
                _extract_django_urlpatterns(stmt.value, lines, augmented=True)
        elif isinstance(stmt, ast.ClassDef):
            _extract_py_class(stmt, "", lines, tags=tags)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _extract_py_function(stmt, "", lines, tags=tags)

    return "\n".join(lines), tags


def extract_python_skeleton(source: str) -> str:
    """Parse Python source with ast and return a compact structural skeleton."""
    skeleton, _ = extract_python_skeleton_with_tags(source)
    return skeleton


# ---------------------------------------------------------------------------
# TypeScript / JavaScript lexical skeleton extractor
# ---------------------------------------------------------------------------

_REGEX_PREV_KEYWORDS: frozenset[str] = frozenset({
    "return",
    "typeof",
    "void",
    "delete",
    "throw",
    "case",
    "in",
    "of",
    "else",
    "new",
    "yield",
    "await",
})
_REGEX_PREV_CHARS: frozenset[str] = frozenset("=([,:;!&|?{}~^+-*%<>")


def _is_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch in ("_", "$")


def _is_ident_part(ch: str) -> bool:
    return ch.isalnum() or ch in ("_", "$")


def _skip_ws(src: str, idx: int) -> int:
    n = len(src)
    while idx < n and src[idx].isspace():
        idx += 1
    return idx


def _skip_ws_and_comments(src: str, idx: int) -> int:
    n = len(src)
    while idx < n:
        if src[idx].isspace():
            idx += 1
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            end = src.find("*/", idx + 2)
            idx = n if end == -1 else end + 2
        else:
            break
    return idx


def _scan_string(src: str, idx: int) -> int:
    """Advance past a single- or double-quoted string literal starting at idx."""
    quote = src[idx]
    idx += 1
    n = len(src)
    while idx < n:
        ch = src[idx]
        if ch == "\\":
            idx += 2
        elif ch == quote:
            return idx + 1
        else:
            idx += 1
    return n


def _scan_regex(src: str, idx: int) -> int:
    """Advance past a JS/TS regex literal starting at idx ('/')."""
    idx += 1
    n = len(src)
    in_class = False
    while idx < n:
        ch = src[idx]
        if ch == "\\":
            idx += 2
        elif ch == "[":
            in_class = True
            idx += 1
        elif ch == "]" and in_class:
            in_class = False
            idx += 1
        elif ch == "/" and not in_class:
            idx += 1
            while idx < n and src[idx].isalpha():
                idx += 1
            return idx
        elif ch == "\n":
            return idx
        else:
            idx += 1
    return n


def _scan_template(src: str, idx: int) -> int:
    """Advance past a template literal (`...${...}...`) starting at idx."""
    idx += 1
    n = len(src)
    while idx < n:
        ch = src[idx]
        if ch == "\\":
            idx += 2
        elif ch == "`":
            return idx + 1
        elif src.startswith("${", idx):
            idx = _scan_balanced(src, idx + 1, "{", "}")
        else:
            idx += 1
    return n


def _prev_token_allows_regex(src: str, slash_idx: int) -> bool:
    """Heuristic check for whether '/' at slash_idx begins a regex literal."""
    j = slash_idx - 1
    while j >= 0 and src[j].isspace():
        j -= 1
    if j < 0:
        return True
    ch = src[j]
    if ch in _REGEX_PREV_CHARS:
        return True
    if _is_ident_part(ch):
        k = j
        while k >= 0 and _is_ident_part(src[k]):
            k -= 1
        word = src[k + 1 : j + 1]
        return word in _REGEX_PREV_KEYWORDS
    return False


def _scan_balanced(src: str, idx: int, open_ch: str, close_ch: str) -> int:
    """Advance past balanced delimiters starting at open_ch."""
    n = len(src)
    depth = 0
    while idx < n:
        ch = src[idx]
        if ch in ("'", '"'):
            idx = _scan_string(src, idx)
        elif ch == "`":
            idx = _scan_template(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            end = src.find("*/", idx + 2)
            idx = n if end == -1 else end + 2
        elif ch == "/" and _prev_token_allows_regex(src, idx):
            idx = _scan_regex(src, idx)
        elif ch == open_ch:
            depth += 1
            idx += 1
        elif ch == close_ch:
            depth -= 1
            idx += 1
            if depth <= 0:
                return idx
        else:
            idx += 1
    return n


def _scan_angle_generics(src: str, idx: int) -> int:
    """Advance past a TypeScript generic list '<...>' starting at idx."""
    n = len(src)
    depth = 0
    while idx < n:
        ch = src[idx]
        if ch in ("'", '"'):
            idx = _scan_string(src, idx)
        elif ch == "`":
            idx = _scan_template(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            end = src.find("*/", idx + 2)
            idx = n if end == -1 else end + 2
        elif ch == "(":
            idx = _scan_balanced(src, idx, "(", ")")
        elif ch == "{":
            idx = _scan_balanced(src, idx, "{", "}")
        elif ch == "[":
            idx = _scan_balanced(src, idx, "[", "]")
        elif ch == "<":
            depth += 1
            idx += 1
        elif ch == ">":
            if idx > 0 and src[idx - 1] == "=":
                idx += 1
                continue
            depth -= 1
            idx += 1
            if depth <= 0:
                return idx
        else:
            idx += 1
    return n


def _read_ident(src: str, idx: int) -> tuple[str, int]:
    """Read an identifier starting at idx; returns (ident, next_idx)."""
    n = len(src)
    if idx >= n or not _is_ident_start(src[idx]):
        return "", idx
    end = idx + 1
    while end < n and _is_ident_part(src[end]):
        end += 1
    return src[idx:end], end


def _last_sig_token(src: str, before_idx: int) -> str:
    """Return the last non-whitespace character or '=>' before before_idx."""
    j = before_idx - 1
    while j >= 0 and src[j].isspace():
        j -= 1
    if j < 0:
        return ""
    if j >= 1 and src[j - 1 : j + 1] == "=>":
        return "=>"
    return src[j]


def _scan_function_signature_end(src: str, idx: int) -> tuple[int, bool]:
    """Scan past function parameters and optional return type.

    Returns (end_idx, has_body) where end_idx points to the opening '{' of the
    body when has_body is True, or just past ';' / statement end when False.
    """
    n = len(src)
    while idx < n:
        idx = _skip_ws_and_comments(src, idx)
        if idx >= n:
            return n, False
        ch = src[idx]
        if ch == "(":
            idx = _scan_balanced(src, idx, "(", ")")
        elif ch == "<":
            idx = _scan_angle_generics(src, idx)
        elif ch == "[":
            idx = _scan_balanced(src, idx, "[", "]")
        elif ch == "{":
            prev = _last_sig_token(src, idx)
            if prev in (":", "|", "&", "=>", ",", "("):
                idx = _scan_balanced(src, idx, "{", "}")
            else:
                return idx, True
        elif ch == ";":
            return idx + 1, False
        else:
            idx += 1
    return n, False


def _scan_statement_end(src: str, idx: int) -> int:
    """Scan until ';' or newline boundary at depth 0 (for type aliases / expressions)."""
    n = len(src)
    brace = 0
    paren = 0
    bracket = 0
    angle = 0

    while idx < n:
        ch = src[idx]
        if ch in ("'", '"'):
            idx = _scan_string(src, idx)
        elif ch == "`":
            idx = _scan_template(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            end = src.find("*/", idx + 2)
            idx = n if end == -1 else end + 2
        elif ch == "/" and _prev_token_allows_regex(src, idx):
            idx = _scan_regex(src, idx)
        elif ch == "{":
            brace += 1
            idx += 1
        elif ch == "}":
            brace = max(0, brace - 1)
            idx += 1
        elif ch == "(":
            paren += 1
            idx += 1
        elif ch == ")":
            paren = max(0, paren - 1)
            idx += 1
        elif ch == "[":
            bracket += 1
            idx += 1
        elif ch == "]":
            bracket = max(0, bracket - 1)
            idx += 1
        elif ch == "<":
            angle += 1
            idx += 1
        elif ch == ">":
            if not (idx > 0 and src[idx - 1] == "="):
                angle = max(0, angle - 1)
            idx += 1
        elif ch == ";" and brace == 0 and paren == 0 and bracket == 0:
            return idx + 1
        elif ch == "\n" and brace == 0 and paren == 0 and bracket == 0:
            nxt = _skip_ws_and_comments(src, idx + 1)
            if nxt >= n:
                return idx
            ident, _ = _read_ident(src, nxt)
            if ident in (
                "export",
                "import",
                "const",
                "let",
                "var",
                "function",
                "async",
                "class",
                "abstract",
                "interface",
                "type",
                "enum",
                "declare",
            ):
                return idx
            idx += 1
        else:
            idx += 1
    return n


def _extract_ts_class_members(body_src: str) -> list[str]:
    """Extract class fields and method signatures from inside a class body."""
    members: list[str] = []
    idx = 0
    n = len(body_src)

    while idx < n:
        idx = _skip_ws_and_comments(body_src, idx)
        if idx >= n:
            break

        start = idx
        # Capture leading decorators like @Injectable()
        while idx < n and body_src[idx] == "@":
            idx += 1
            _, idx = _read_ident(body_src, idx)
            idx = _skip_ws(body_src, idx)
            if idx < n and body_src[idx] == "(":
                idx = _scan_balanced(body_src, idx, "(", ")")
            idx = _skip_ws_and_comments(body_src, idx)

        if idx >= n:
            break

        # Scan member signature until ';', '{', or '=' arrow
        paren_seen = False
        has_equals = False
        while idx < n:
            idx = _skip_ws_and_comments(body_src, idx)
            if idx >= n:
                break
            ch = body_src[idx]
            if ch in ("'", '"'):
                idx = _scan_string(body_src, idx)
            elif ch == "`":
                idx = _scan_template(body_src, idx)
            elif ch == "(":
                paren_seen = True
                idx = _scan_balanced(body_src, idx, "(", ")")
            elif ch == "<":
                idx = _scan_angle_generics(body_src, idx)
            elif ch == "[":
                idx = _scan_balanced(body_src, idx, "[", "]")
            elif ch == "{":
                prev = _last_sig_token(body_src, idx)
                if prev in (":", "|", "&", "=>", ",", "("):
                    idx = _scan_balanced(body_src, idx, "{", "}")
                else:
                    sig = " ".join(body_src[start:idx].split())
                    if sig:
                        members.append(f"  {sig} {{ /* ... */ }}")
                    idx = _scan_balanced(body_src, idx, "{", "}")
                    break
            elif ch == ";":
                raw_member = " ".join(body_src[start:idx].split())
                if raw_member:
                    members.append(f"  {raw_member};")
                idx += 1
                break
            elif body_src.startswith("=>", idx) and has_equals:
                arrow_end = idx + 2
                after_arrow = _skip_ws_and_comments(body_src, arrow_end)
                sig = " ".join(body_src[start:arrow_end].split())
                if after_arrow < n and body_src[after_arrow] == "{":
                    members.append(f"  {sig} {{ /* ... */ }};")
                    idx = _scan_balanced(body_src, after_arrow, "{", "}")
                    nxt = _skip_ws(body_src, idx)
                    if nxt < n and body_src[nxt] == ";":
                        idx = nxt + 1
                else:
                    members.append(f"  {sig} /* ... */;")
                    idx = _scan_statement_end(body_src, after_arrow)
                break
            elif ch == "=" and not body_src.startswith("=>", idx) and not body_src.startswith("==", idx):
                has_equals = True
                idx += 1
            else:
                idx += 1
        else:
            tail = " ".join(body_src[start:idx].split())
            if tail:
                members.append(f"  {tail}")

    return members


def _find_top_level_operator(
    src: str,
    start: int,
    end: int,
    op: str,
) -> int | None:
    """Find '=' or '=>' at brace/paren/bracket/angle depth 0 inside src[start:end]."""
    idx = start
    paren = 0
    brace = 0
    bracket = 0
    angle = 0

    while idx < end:
        ch = src[idx]
        if ch in ("'", '"'):
            idx = _scan_string(src, idx)
        elif ch == "`":
            idx = _scan_template(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = end if nl == -1 else min(end, nl + 1)
        elif src.startswith("/*", idx):
            close = src.find("*/", idx + 2)
            idx = end if close == -1 else min(end, close + 2)
        elif ch == "/" and _prev_token_allows_regex(src, idx):
            idx = _scan_regex(src, idx)
        elif ch == "(":
            paren += 1
            idx += 1
        elif ch == ")":
            paren = max(0, paren - 1)
            idx += 1
        elif ch == "{":
            brace += 1
            idx += 1
        elif ch == "}":
            brace = max(0, brace - 1)
            idx += 1
        elif ch == "[":
            bracket += 1
            idx += 1
        elif ch == "]":
            bracket = max(0, bracket - 1)
            idx += 1
        elif ch == "<":
            angle += 1
            idx += 1
        elif ch == ">":
            if not (idx > 0 and src[idx - 1] == "="):
                angle = max(0, angle - 1)
            idx += 1
        elif paren == 0 and brace == 0 and bracket == 0 and angle == 0:
            if op == "=>" and src.startswith("=>", idx):
                return idx
            if (
                op == "="
                and ch == "="
                and not src.startswith("=>", idx)
                and not src.startswith("==", idx)
                and (idx == start or src[idx - 1] not in ("<", ">", "!"))
            ):
                return idx
            idx += 1
        else:
            idx += 1
    return None


def _find_top_level_equals(src: str, start: int, end: int) -> int | None:
    """Find assignment '=' at depth 0 inside src[start:end]."""
    return _find_top_level_operator(src, start, end, "=")


def _find_top_level_arrow(src: str, start: int, end: int) -> int | None:
    """Find '=>' at depth 0 inside src[start:end]."""
    return _find_top_level_operator(src, start, end, "=>")


def extract_ts_js_skeleton(source: str) -> str:
    """Extract exported interfaces, types, enums, classes, functions, and arrow functions."""
    blocks: list[str] = []
    idx = 0
    n = len(source)

    while idx < n:
        idx = _skip_ws_and_comments(source, idx)
        if idx >= n:
            break

        ch = source[idx]
        if ch in ("'", '"'):
            idx = _scan_string(source, idx)
            continue
        if ch == "`":
            idx = _scan_template(source, idx)
            continue
        if ch == "{":
            idx = _scan_balanced(source, idx, "{", "}")
            continue
        if ch == "(":
            idx = _scan_balanced(source, idx, "(", ")")
            continue
        if ch == "[":
            idx = _scan_balanced(source, idx, "[", "]")
            continue
        if ch == "/" and _prev_token_allows_regex(source, idx):
            idx = _scan_regex(source, idx)
            continue

        if not _is_ident_start(ch):
            idx += 1
            continue

        ident, next_idx = _read_ident(source, idx)
        if ident != "export":
            idx = next_idx
            continue

        export_start = idx
        cur = _skip_ws_and_comments(source, next_idx)
        kw, after_kw = _read_ident(source, cur)

        if kw in ("default", "declare"):
            cur = _skip_ws_and_comments(source, after_kw)
            kw, after_kw = _read_ident(source, cur)

        if kw in ("interface", "enum"):
            # Keep full interface or enum body
            scan = after_kw
            while scan < n and source[scan] != "{":
                if source[scan] == "<":
                    scan = _scan_angle_generics(source, scan)
                elif source[scan] == ";":
                    break
                else:
                    scan += 1
            if scan < n and source[scan] == "{":
                end_idx = _scan_balanced(source, scan, "{", "}")
                blocks.append(source[export_start:end_idx].strip())
                idx = end_idx
            else:
                end_idx = _scan_statement_end(source, after_kw)
                blocks.append(source[export_start:end_idx].strip())
                idx = end_idx
            continue

        if kw == "type":
            end_idx = _scan_statement_end(source, after_kw)
            blocks.append(source[export_start:end_idx].strip())
            idx = end_idx
            continue

        if kw == "abstract":
            cur2 = _skip_ws_and_comments(source, after_kw)
            kw2, after_kw2 = _read_ident(source, cur2)
            if kw2 == "class":
                kw, after_kw = kw2, after_kw2

        if kw == "class":
            scan = after_kw
            while scan < n and source[scan] != "{":
                if source[scan] == "<":
                    scan = _scan_angle_generics(source, scan)
                elif source[scan] in ("'", '"'):
                    scan = _scan_string(source, scan)
                else:
                    scan += 1
            if scan < n and source[scan] == "{":
                header = " ".join(source[export_start:scan].split())
                body_end = _scan_balanced(source, scan, "{", "}")
                body_inner = source[scan + 1 : body_end - 1]
                members = _extract_ts_class_members(body_inner)
                if members:
                    blocks.append(f"{header} {{\n" + "\n".join(members) + "\n}")
                else:
                    blocks.append(f"{header} {{}}")
                idx = body_end
            else:
                idx = after_kw
            continue

        if kw == "async":
            cur2 = _skip_ws_and_comments(source, after_kw)
            kw2, after_kw2 = _read_ident(source, cur2)
            if kw2 == "function":
                kw, after_kw = kw2, after_kw2

        if kw == "function":
            sig_end, has_body = _scan_function_signature_end(source, after_kw)
            sig = " ".join(source[export_start:sig_end].split())
            if has_body:
                blocks.append(f"{sig} {{ /* ... */ }}")
                idx = _scan_balanced(source, sig_end, "{", "}")
            else:
                blocks.append(sig)
                idx = sig_end
            continue

        if kw == "const":
            cur2 = _skip_ws_and_comments(source, after_kw)
            const_kw, after_const_kw = _read_ident(source, cur2)
            if const_kw == "enum":
                scan = after_const_kw
                while scan < n and source[scan] != "{":
                    scan += 1
                if scan < n and source[scan] == "{":
                    end_idx = _scan_balanced(source, scan, "{", "}")
                    blocks.append(source[export_start:end_idx].strip())
                    idx = end_idx
                    continue

            stmt_end = _scan_statement_end(source, after_kw)
            # Find the top-level '=' assignment before looking for '=>'
            eq_pos = _find_top_level_equals(source, after_const_kw, stmt_end)
            arrow_idx = (
                _find_top_level_arrow(source, eq_pos + 1, stmt_end)
                if eq_pos is not None
                else None
            )
            if arrow_idx is not None:
                sig = " ".join(source[export_start : arrow_idx + 2].split())
                after_arrow = _skip_ws_and_comments(source, arrow_idx + 2)
                if after_arrow < n and source[after_arrow] == "{":
                    blocks.append(f"{sig} {{ /* ... */ }};")
                    idx = _scan_balanced(source, after_arrow, "{", "}")
                    nxt = _skip_ws(source, idx)
                    if nxt < n and source[nxt] == ";":
                        idx = nxt + 1
                else:
                    blocks.append(f"{sig} /* ... */;")
                    idx = stmt_end
            else:
                if (
                    eq_pos is not None
                    and const_kw
                    and const_kw.isupper()
                    and any(c.isalpha() for c in const_kw)
                ):
                    lhs = " ".join(source[export_start:eq_pos].split())
                    rhs = _truncate_preview(source[eq_pos + 1 : stmt_end].rstrip(";"))
                    blocks.append(f"{lhs} = {rhs};")
                idx = stmt_end
            continue

        idx = after_kw

    return "\n\n".join(blocks)


# ---------------------------------------------------------------------------
# Rust (.rs) lexical skeleton extractor
# ---------------------------------------------------------------------------

_TAURI_CMD_RE = re.compile(r"#\[\s*tauri\s*::\s*command\s*\]")


def _skip_rs_ws_and_comments(src: str, idx: int) -> int:
    """Skip whitespace, // comments, and nested /* ... */ block comments."""
    n = len(src)
    while idx < n:
        if src[idx].isspace():
            idx += 1
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            depth = 1
            idx += 2
            while idx < n and depth > 0:
                if src.startswith("/*", idx):
                    depth += 1
                    idx += 2
                elif src.startswith("*/", idx):
                    depth -= 1
                    idx += 2
                else:
                    idx += 1
        else:
            break
    return idx


def _scan_rs_raw_string(src: str, idx: int) -> tuple[bool, int]:
    """Scan a Rust raw string (r\"...\", r#\"...\"#, br#\"...\"#) if present at idx."""
    n = len(src)
    pos = idx
    if pos < n and src[pos] == "b":
        pos += 1
    if pos >= n or src[pos] != "r":
        return False, idx
    pos += 1
    hashes = 0
    while pos < n and src[pos] == "#":
        hashes += 1
        pos += 1
    if pos >= n or src[pos] != '"':
        return False, idx
    pos += 1
    closing = '"' + ("#" * hashes)
    end = src.find(closing, pos)
    return True, (n if end == -1 else end + len(closing))


def _scan_rs_char_or_lifetime(src: str, idx: int) -> int:
    """Advance past a Rust char literal ('x', '\\n') or lifetime ('a, '_)."""
    n = len(src)
    if idx + 1 >= n:
        return idx + 1
    nxt = src[idx + 1]
    if nxt == "\\":
        pos = idx + 2
        while pos < n:
            if src[pos] == "\\":
                pos += 2
            elif src[pos] == "'":
                return pos + 1
            elif src[pos] == "\n":
                return pos
            else:
                pos += 1
        return n
    if idx + 2 < n and src[idx + 2] == "'" and nxt != "'":
        return idx + 3
    return idx + 1


def _scan_rs_balanced(src: str, idx: int, open_ch: str, close_ch: str) -> int:
    """Advance past balanced Rust delimiters starting at open_ch."""
    n = len(src)
    depth = 0
    while idx < n:
        ch = src[idx]
        if ch in ("r", "b"):
            matched, next_pos = _scan_rs_raw_string(src, idx)
            if matched:
                idx = next_pos
                continue
        if ch == '"':
            idx = _scan_string(src, idx)
        elif ch == "'":
            idx = _scan_rs_char_or_lifetime(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            idx = _skip_rs_ws_and_comments(src, idx)
        elif ch == open_ch:
            depth += 1
            idx += 1
        elif ch == close_ch:
            depth -= 1
            idx += 1
            if depth <= 0:
                return idx
        else:
            idx += 1
    return n


def _scan_rs_to_semicolon_or_brace(src: str, idx: int) -> tuple[int, str]:
    """Scan a Rust item header/statement until top-level '{' or ';'."""
    n = len(src)
    paren = 0
    bracket = 0
    angle = 0

    while idx < n:
        ch = src[idx]
        if ch in ("r", "b"):
            matched, next_pos = _scan_rs_raw_string(src, idx)
            if matched:
                idx = next_pos
                continue
        if ch == '"':
            idx = _scan_string(src, idx)
        elif ch == "'":
            idx = _scan_rs_char_or_lifetime(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            idx = _skip_rs_ws_and_comments(src, idx)
        elif ch == "(":
            paren += 1
            idx += 1
        elif ch == ")":
            paren = max(0, paren - 1)
            idx += 1
        elif ch == "[":
            bracket += 1
            idx += 1
        elif ch == "]":
            bracket = max(0, bracket - 1)
            idx += 1
        elif ch == "<":
            angle += 1
            idx += 1
        elif ch == ">":
            if not (idx > 0 and src[idx - 1] in ("=", "-")):
                angle = max(0, angle - 1)
            idx += 1
        elif paren == 0 and bracket == 0 and angle == 0:
            if ch == "{":
                return idx, "{"
            if ch == ";":
                return idx + 1, ";"
            idx += 1
        else:
            idx += 1
    return n, ""


def _consume_rs_visibility_and_mods(
    src: str,
    idx: int,
) -> tuple[bool, str, int]:
    """Consume optional Rust visibility and fn/item modifiers starting at idx.

    Returns (is_pub, next_keyword, after_keyword_idx).
    """
    n = len(src)
    is_pub = False

    while idx < n:
        idx = _skip_rs_ws_and_comments(src, idx)
        if idx >= n or not _is_ident_start(src[idx]):
            return is_pub, "", idx
        kw, after_kw = _read_ident(src, idx)

        if kw == "pub":
            is_pub = True
            nxt = _skip_rs_ws_and_comments(src, after_kw)
            if nxt < n and src[nxt] == "(":
                after_kw = _scan_rs_balanced(src, nxt, "(", ")")
            idx = after_kw
            continue

        if kw in ("unsafe", "async", "const"):
            nxt = _skip_rs_ws_and_comments(src, after_kw)
            nxt_kw, _ = _read_ident(src, nxt)
            if kw == "const" and nxt_kw not in ("fn", "unsafe", "extern"):
                return is_pub, kw, after_kw
            idx = after_kw
            continue

        if kw == "extern":
            nxt = _skip_rs_ws_and_comments(src, after_kw)
            if nxt < n and src[nxt] == '"':
                after_kw = _scan_string(src, nxt)
            idx = after_kw
            continue

        return is_pub, kw, after_kw

    return is_pub, "", n


def _extract_rs_block_members(body_src: str) -> tuple[list[str], bool]:
    """Extract method signatures and associated items inside a Rust impl or trait block."""
    members: list[str] = []
    has_tauri = False
    idx = 0
    n = len(body_src)
    pending_attrs: list[str] = []

    while idx < n:
        idx = _skip_rs_ws_and_comments(body_src, idx)
        if idx >= n:
            break

        if body_src.startswith("#[", idx):
            attr_end = _scan_rs_balanced(body_src, idx + 1, "[", "]")
            attr_text = " ".join(body_src[idx:attr_end].split())
            pending_attrs.append(attr_text)
            if _TAURI_CMD_RE.search(attr_text):
                has_tauri = True
            idx = attr_end
            continue

        item_start = idx
        _, kw, after_kw = _consume_rs_visibility_and_mods(body_src, idx)

        if kw == "fn":
            end_pos, delim = _scan_rs_to_semicolon_or_brace(body_src, after_kw)
            if delim == "{":
                sig = " ".join(body_src[item_start:end_pos].split())
                for attr in pending_attrs:
                    members.append(f"  {attr}")
                members.append(f"  {sig} {{ /* ... */ }}")
                idx = _scan_rs_balanced(body_src, end_pos, "{", "}")
            elif delim == ";":
                sig = " ".join(body_src[item_start:end_pos].split())
                for attr in pending_attrs:
                    members.append(f"  {attr}")
                members.append(f"  {sig}")
                idx = end_pos
            else:
                idx = end_pos
            pending_attrs = []
            continue

        if kw in ("type", "const"):
            end_pos, delim = _scan_rs_to_semicolon_or_brace(body_src, after_kw)
            if delim == ";":
                decl = " ".join(body_src[item_start:end_pos].split())
                for attr in pending_attrs:
                    members.append(f"  {attr}")
                members.append(f"  {decl}")
                idx = end_pos
            elif delim == "{":
                idx = _scan_rs_balanced(body_src, end_pos, "{", "}")
            else:
                idx = end_pos
            pending_attrs = []
            continue

        # Skip unrecognized statement or block
        end_pos, delim = _scan_rs_to_semicolon_or_brace(body_src, max(idx + 1, after_kw))
        idx = _scan_rs_balanced(body_src, end_pos, "{", "}") if delim == "{" else end_pos
        pending_attrs = []

    return members, has_tauri


def extract_rust_skeleton_with_tags(source: str) -> tuple[str, list[str]]:
    """Extract Rust structs, enums, traits, impls, pub fns, and Tauri commands."""
    blocks: list[str] = []
    tags: list[str] = []
    idx = 0
    n = len(source)
    pending_attrs: list[str] = []

    while idx < n:
        idx = _skip_rs_ws_and_comments(source, idx)
        if idx >= n:
            break

        if source.startswith("#![", idx):
            idx = _scan_rs_balanced(source, idx + 2, "[", "]")
            continue

        if source.startswith("#[", idx):
            attr_end = _scan_rs_balanced(source, idx + 1, "[", "]")
            attr_text = " ".join(source[idx:attr_end].split())
            pending_attrs.append(attr_text)
            if _TAURI_CMD_RE.search(attr_text):
                _add_tag(tags, "[Tauri Commands]")
            idx = attr_end
            continue

        item_start = idx
        is_pub, kw, after_kw = _consume_rs_visibility_and_mods(source, idx)

        if kw in ("struct", "enum"):
            end_pos, delim = _scan_rs_to_semicolon_or_brace(source, after_kw)
            if delim == "{":
                body_end = _scan_rs_balanced(source, end_pos, "{", "}")
                item_text = source[item_start:body_end].strip()
                idx = body_end
            elif delim == ";":
                item_text = source[item_start:end_pos].strip()
                idx = end_pos
            else:
                item_text = ""
                idx = end_pos
            if item_text:
                prefix = "\n".join(pending_attrs)
                blocks.append(f"{prefix}\n{item_text}" if prefix else item_text)
            pending_attrs = []
            continue

        if kw in ("trait", "impl"):
            end_pos, delim = _scan_rs_to_semicolon_or_brace(source, after_kw)
            if delim == "{":
                header = " ".join(source[item_start:end_pos].split())
                body_end = _scan_rs_balanced(source, end_pos, "{", "}")
                body_inner = source[end_pos + 1 : body_end - 1]
                members, has_tauri = _extract_rs_block_members(body_inner)
                if has_tauri:
                    _add_tag(tags, "[Tauri Commands]")
                prefix = "\n".join(pending_attrs)
                if members:
                    rendered = f"{header} {{\n" + "\n".join(members) + "\n}}"
                else:
                    rendered = f"{header} {{}}"
                blocks.append(f"{prefix}\n{rendered}" if prefix else rendered)
                idx = body_end
            else:
                idx = end_pos
            pending_attrs = []
            continue

        if kw == "fn":
            has_tauri_cmd = any(_TAURI_CMD_RE.search(a) for a in pending_attrs)
            end_pos, delim = _scan_rs_to_semicolon_or_brace(source, after_kw)
            if is_pub or has_tauri_cmd:
                sig = " ".join(source[item_start:end_pos].split())
                prefix = "\n".join(pending_attrs)
                if delim == "{":
                    rendered = f"{sig} {{ /* ... */ }}"
                    idx = _scan_rs_balanced(source, end_pos, "{", "}")
                else:
                    rendered = sig
                    idx = end_pos
                blocks.append(f"{prefix}\n{rendered}" if prefix else rendered)
            else:
                idx = _scan_rs_balanced(source, end_pos, "{", "}") if delim == "{" else end_pos
            pending_attrs = []
            continue

        if kw in ("type", "const", "static"):
            end_pos, delim = _scan_rs_to_semicolon_or_brace(source, after_kw)
            if is_pub and delim == ";":
                decl = " ".join(source[item_start:end_pos].split())
                prefix = "\n".join(pending_attrs)
                blocks.append(f"{prefix}\n{decl}" if prefix else decl)
                idx = end_pos
            else:
                idx = _scan_rs_balanced(source, end_pos, "{", "}") if delim == "{" else end_pos
            pending_attrs = []
            continue

        # Skip other items (use, mod, macro invocations, etc.)
        end_pos, delim = _scan_rs_to_semicolon_or_brace(source, max(idx + 1, after_kw))
        idx = _scan_rs_balanced(source, end_pos, "{", "}") if delim == "{" else end_pos
        pending_attrs = []

    return "\n\n".join(blocks), tags


def extract_rust_skeleton(source: str) -> str:
    """Extract structural skeleton for a Rust (.rs) source file."""
    skeleton, _ = extract_rust_skeleton_with_tags(source)
    return skeleton


# ---------------------------------------------------------------------------
# Framework path detectors & language filter helpers
# ---------------------------------------------------------------------------


def _detect_nextjs_tags(rel_path: str, file_path: Path) -> list[str]:
    """Detect Next.js App Router special files and resolve their URL route path."""
    stem = file_path.stem.lower()
    label = _NEXTJS_SPECIAL_STEMS.get(stem)
    if label is None:
        return []

    if stem == "middleware":
        return [f"[{label}]"]

    rel_parts = rel_path.split("/")
    route_dirs: list[str] | None = None
    if "app" in rel_parts[:-1]:
        app_idx = rel_parts[:-1].index("app")
        route_dirs = rel_parts[app_idx + 1 : -1]
    else:
        abs_parts = file_path.resolve().parts[:-1]
        if "app" in abs_parts:
            last_app = len(abs_parts) - 1 - abs_parts[::-1].index("app")
            route_dirs = list(abs_parts[last_app + 1 :])

    if route_dirs is None:
        return []

    filtered = [
        seg
        for seg in route_dirs
        if not (seg.startswith("(") and seg.endswith(")")) and not seg.startswith("@")
    ]
    resolved_route = "/" + "/".join(filtered) if filtered else "/"
    return [f"[{label}: {resolved_route}]"]


def parse_lang_filter(raw_lang: str) -> frozenset[str]:
    """Parse --lang comma-separated aliases into a set of extensions.

    Raises ValueError on unknown or empty language tokens.
    """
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


# ---------------------------------------------------------------------------
# .gitignore parser, architectural scorer, and token budget engine
# ---------------------------------------------------------------------------


def _compile_gitignore_regex(pattern: str, *, anchored: bool) -> re.Pattern[str]:
    """Compile a gitignore glob pattern into a POSIX-path regex."""
    regex_parts: list[str] = []
    i = 0
    n = len(pattern)

    while i < n:
        if pattern.startswith("**/", i):
            regex_parts.append("(?:.+/)?")
            i += 3
            continue
        if pattern.startswith("/**", i):
            regex_parts.append("(?:/.*)?")
            i += 3
            continue
        if pattern.startswith("**", i):
            regex_parts.append(".*")
            i += 2
            continue

        ch = pattern[i]
        if ch == "*":
            regex_parts.append("[^/]*")
        elif ch == "?":
            regex_parts.append("[^/]")
        elif ch == "[":
            end = pattern.find("]", i + 1)
            if end != -1:
                inner = pattern[i + 1 : end]
                if inner.startswith("!"):
                    inner = "^" + inner[1:]
                regex_parts.append(f"[{inner}]")
                i = end + 1
                continue
            regex_parts.append(re.escape(ch))
        else:
            regex_parts.append(re.escape(ch))
        i += 1

    body = "".join(regex_parts)
    prefix = "^" if anchored else "(?:^|/)"
    return re.compile(f"{prefix}{body}$")


@dataclass(frozen=True)
class GitIgnoreRule:
    """Single parsed rule from a .gitignore file."""

    base_rel: str
    raw_pattern: str
    negated: bool
    dir_only: bool
    anchored: bool
    regex: re.Pattern[str]

    def _scope_subpath(self, rel_path: str) -> str | None:
        if not self.base_rel:
            return rel_path
        if rel_path == self.base_rel:
            return ""
        prefix = self.base_rel + "/"
        if rel_path.startswith(prefix):
            return rel_path[len(prefix) :]
        return None

    def matches_exact(self, rel_path: str, *, is_dir: bool) -> bool:
        """Return True if this rule matches rel_path itself."""
        if self.dir_only and not is_dir:
            return False
        sub = self._scope_subpath(rel_path)
        if not sub:
            return False
        return self.regex.match(sub) is not None

    def matches_path_or_ancestor(self, rel_path: str, *, is_dir: bool) -> bool:
        """Return True if this rule matches rel_path or any ancestor directory."""
        if self.matches_exact(rel_path, is_dir=is_dir):
            return True
        if self.negated:
            return False
        parts = rel_path.split("/")
        for depth in range(1, len(parts)):
            ancestor = "/".join(parts[:depth])
            if self.matches_exact(ancestor, is_dir=True):
                return True
        return False

    def could_match_inside(self, rel_dir: str) -> bool:
        """Return True if a negated rule could un-ignore an entry inside rel_dir."""
        if not self.negated:
            return False
        sub = self._scope_subpath(rel_dir)
        if sub is None:
            return self.base_rel.startswith(rel_dir + "/")
        if not self.anchored or "**" in self.raw_pattern:
            return True
        return self.raw_pattern.startswith(sub + "/") or sub == self.raw_pattern


class GitIgnoreMatcher:
    """Evaluates nested .gitignore rules with git-compatible last-match-wins semantics."""

    def __init__(self) -> None:
        self.rules: list[GitIgnoreRule] = []
        self._loaded_dirs: set[str] = set()

    def load_directory(self, dir_path: Path, base_rel: str) -> None:
        """Load .gitignore from dir_path if present and not already loaded."""
        if base_rel in self._loaded_dirs:
            return
        self._loaded_dirs.add(base_rel)
        gi_path = dir_path / ".gitignore"
        if not gi_path.is_file():
            return
        try:
            content = gi_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return

        for raw_line in content.splitlines():
            rule = self._parse_line(raw_line, base_rel)
            if rule is not None:
                self.rules.append(rule)

    @staticmethod
    def _parse_line(raw_line: str, base_rel: str) -> GitIgnoreRule | None:
        line = raw_line.rstrip("\r\n")
        if not line.strip():
            return None
        # Trim trailing unescaped spaces
        while line.endswith(" ") and not line.endswith("\\ "):
            line = line[:-1]
        if not line or line.startswith("#"):
            return None

        negated = False
        if line.startswith("!"):
            negated = True
            line = line[1:]
        elif line.startswith("\\#") or line.startswith("\\!"):
            line = line[1:]

        line = line.replace("\\ ", " ").replace("\\", "/")
        if not line:
            return None

        dir_only = line.endswith("/")
        if dir_only:
            line = line.rstrip("/")
        if not line:
            return None

        anchored = line.startswith("/") or ("/" in line)
        if line.startswith("/"):
            line = line.lstrip("/")
        if not line:
            return None

        return GitIgnoreRule(
            base_rel=base_rel,
            raw_pattern=line,
            negated=negated,
            dir_only=dir_only,
            anchored=anchored,
            regex=_compile_gitignore_regex(line, anchored=anchored),
        )

    def is_ignored(self, rel_path: str, *, is_dir: bool) -> bool:
        """Evaluate all loaded rules in order; last matching rule wins."""
        ignored = False
        for rule in self.rules:
            if rule.matches_path_or_ancestor(rel_path, is_dir=is_dir):
                ignored = not rule.negated
        return ignored

    def should_prune_dir(self, rel_dir: str) -> bool:
        """Return True if rel_dir is ignored and no negation rule targets inside it."""
        if not self.is_ignored(rel_dir, is_dir=True):
            return False
        return not any(rule.could_match_inside(rel_dir) for rule in self.rules)


def parse_focus_keywords(raw_focus: str | None) -> tuple[str, ...]:
    """Parse --focus comma-separated keywords into lowercase tokens."""
    if not raw_focus:
        return ()
    return tuple(tok.strip().lower() for tok in raw_focus.split(",") if tok.strip())


def score_file(
    rel_path: str,
    tags: list[str] | tuple[str, ...] = (),
    skeleton: str = "",
    focus_keywords: tuple[str, ...] = (),
    extra_boost: int = 0,
) -> int:
    """Compute a deterministic architectural importance score for a file."""
    norm_path = rel_path.replace("\\", "/")
    lower_path = norm_path.lower()
    parts = [p for p in lower_path.split("/") if p]
    filename = parts[-1] if parts else ""
    stem = Path(filename).stem.lower()
    dir_parts = set(parts[:-1])

    # Tier 3: Tests, fixtures, seeds, and helper scripts (checked before Tier 1 names)
    is_test_file = (
        bool(dir_parts & _TIER3_DIRS)
        or filename.startswith("test_")
        or filename.endswith(_TIER3_TEST_SUFFIXES)
        or stem in ("conftest", "seed", "seeds", "fixture", "fixtures")
    )

    if is_test_file:
        base_score = 80 if ("test" in filename or bool(dir_parts & {"tests", "test", "__tests__", "spec", "specs"})) else 100
    else:
        has_tier1_tag = any(
            tag in _HIGH_PRIORITY_TAGS or tag.startswith("[Next.js API Route:")
            for tag in tags
        )
        has_tier1_name = (
            filename in _TIER1_EXACT_NAMES
            or stem in (
                "models",
                "model",
                "schemas",
                "schema",
                "serializers",
                "serializer",
                "urls",
                "routes",
                "router",
                "route",
                "settings",
                "config",
            )
        )
        if has_tier1_tag or has_tier1_name:
            base_score = 300
        else:
            has_tier2_hint = (
                bool(dir_parts & _TIER2_DIRS_OR_STEMS)
                or stem in _TIER2_DIRS_OR_STEMS
                or any(tag.startswith("[Next.js ") for tag in tags)
            )
            base_score = 220 if has_tier2_hint else 200

    if focus_keywords:
        haystack_parts = [lower_path]
        if tags:
            haystack_parts.append(" ".join(tags).lower())
        if skeleton:
            haystack_parts.append(skeleton.lower())
        haystack = "\n".join(haystack_parts)
        if any(kw in haystack for kw in focus_keywords):
            base_score += 1000

    return base_score + extra_boost


@dataclass
class _CandidateRecord:
    """Compact extracted skeleton record held for ranking and budget emission."""

    score: int
    rel_path: str
    block_text: str
    raw_chars: int


def _resolve_cache_path(target: Path, *, local_cache: bool) -> Path:
    """Return the JSON cache path in OS temp dir (default) or target root (--local-cache)."""
    if local_cache:
        base_dir = target.parent if target.is_file() else target
        return base_dir / LOCAL_CACHE_FILENAME
    repo_key = hashlib.sha256(target.resolve().as_posix().encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / "hydrogen_cache" / f"{repo_key}.json"


def _load_cache(cache_path: Path) -> dict[str, dict[str, Any]]:
    """Load cache entries if cache exists and matches PARSER_VERSION."""
    if not cache_path.is_file():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict) or data.get("version") != PARSER_VERSION:
        return {}
    entries = data.get("entries")
    return entries if isinstance(entries, dict) else {}


def _save_cache_atomic(cache_path: Path, entries: dict[str, dict[str, Any]]) -> None:
    """Atomically write cache JSON via sibling temp file and os.replace."""
    tmp_path: str | None = None
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            prefix=f".{cache_path.name}.",
            suffix=".tmp",
            dir=str(cache_path.parent),
        )
        payload = {"version": PARSER_VERSION, "entries": entries}
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, separators=(",", ":"), ensure_ascii=False)
            fh.flush()
        os.replace(tmp_path, cache_path)
        tmp_path = None
    except (OSError, TypeError, ValueError):
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _hash_file_sha256(file_path: Path) -> str:
    """Stream file bytes in chunks and return SHA-256 hex digest."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        while chunk := fh.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def _extract_raw_imports_from_py_tree(tree: ast.AST) -> list[str]:
    """Extract raw Python import descriptors from an AST."""
    raw: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                raw.append(f"py:0:{alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                raw.append(f"py:{node.level}:{mod}:{alias.name}")
    return raw


def _strip_c_comments(source: str) -> str:
    """Replace // and /* ... */ comments with spaces while preserving strings and newlines."""
    out: list[str] = []
    idx = 0
    n = len(source)
    while idx < n:
        ch = source[idx]
        if ch in ("'", '"'):
            end = _scan_string(source, idx)
            out.append(source[idx:end])
            idx = end
        elif ch == "`":
            end = _scan_template(source, idx)
            out.append(source[idx:end])
            idx = end
        elif source.startswith("//", idx):
            nl = source.find("\n", idx + 2)
            end = n if nl == -1 else nl
            out.append(" " * (end - idx))
            idx = end
        elif source.startswith("/*", idx):
            depth = 1
            pos = idx + 2
            while pos < n and depth > 0:
                if source.startswith("/*", pos):
                    depth += 1
                    pos += 2
                elif source.startswith("*/", pos):
                    depth -= 1
                    pos += 2
                else:
                    pos += 1
            out.append("".join("\n" if c == "\n" else " " for c in source[idx:pos]))
            idx = pos
        else:
            out.append(ch)
            idx += 1
    return "".join(out)


_TS_IMPORT_RE = re.compile(
    r"""(?:import|export)\s+(?:[\s\S]*?\s+from\s+)?['"]([^'"]+)['"]"""
    r"""|require\(\s*['"]([^'"]+)['"]\s*\)"""
)
_RS_MOD_RE = re.compile(r"(?:^|\s)(?:pub(?:\([^)]*\))?\s+)?mod\s+([A-Za-z_][A-Za-z0-9_]*)\s*;")
_RS_USE_CRATE_RE = re.compile(r"(?:^|\s)(?:pub(?:\([^)]*\))?\s+)?use\s+crate::([^;]+);")


def _extract_raw_imports(source: str, ext: str, py_tree: ast.AST | None = None) -> list[str]:
    """Extract raw import descriptors for Python, TS/JS, or Rust."""
    if ext in PYTHON_EXTENSIONS and py_tree is not None:
        return _extract_raw_imports_from_py_tree(py_tree)

    if ext in TS_JS_EXTENSIONS:
        clean = _strip_c_comments(source)
        specs: list[str] = []
        for match in _TS_IMPORT_RE.finditer(clean):
            spec = match.group(1) or match.group(2)
            if spec:
                specs.append(f"js:{spec}")
        return specs

    if ext in RUST_EXTENSIONS:
        clean = _strip_c_comments(source)
        items: list[str] = []
        for m in _RS_MOD_RE.finditer(clean):
            items.append(f"rs:mod:{m.group(1)}")
        for m in _RS_USE_CRATE_RE.finditer(clean):
            items.append(f"rs:use:{' '.join(m.group(1).split())}")
        return items

    return []


def _parse_source_bytes(
    raw_bytes: bytes,
    ext: str,
    rel_path: str,
    file_path: Path,
) -> tuple[str, int, str | None, list[str], list[str]]:
    """Decode UTF-8 source bytes and extract skeleton, tags, and raw imports."""
    try:
        source = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return "", 0, f"<!-- Skipped ({type(exc).__name__}): {exc} -->", [], []

    raw_chars = len(source)
    if ext in PYTHON_EXTENSIONS:
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            msg = exc.msg or "invalid syntax"
            loc = f"line {exc.lineno}" if exc.lineno else "unknown line"
            return "", raw_chars, f"<!-- SyntaxError: {msg} ({loc}) -->", [], []

        lines: list[str] = []
        tags: list[str] = []
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign):
                _extract_py_assign(stmt, "", lines, class_scope=False, tags=tags)
            elif isinstance(stmt, ast.AnnAssign):
                _extract_py_annassign(stmt, "", lines, class_scope=False, tags=tags)
            elif isinstance(stmt, ast.AugAssign):
                if isinstance(stmt.target, ast.Name) and stmt.target.id == "urlpatterns":
                    _add_tag(tags, "[Django URLs]")
                    _extract_django_urlpatterns(stmt.value, lines, augmented=True)
            elif isinstance(stmt, ast.ClassDef):
                _extract_py_class(stmt, "", lines, tags=tags)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _extract_py_function(stmt, "", lines, tags=tags)

        raw_imports = _extract_raw_imports(source, ext, py_tree=tree)
        return "\n".join(lines), raw_chars, None, tags, raw_imports

    if ext in TS_JS_EXTENSIONS:
        skeleton = extract_ts_js_skeleton(source)
        tags = _detect_nextjs_tags(rel_path or file_path.name, file_path)
        raw_imports = _extract_raw_imports(source, ext)
        return skeleton, raw_chars, None, tags, raw_imports

    if ext in RUST_EXTENSIONS:
        skeleton, tags = extract_rust_skeleton_with_tags(source)
        raw_imports = _extract_raw_imports(source, ext)
        return skeleton, raw_chars, None, tags, raw_imports

    return "", raw_chars, None, [], []


def _extract_file_with_cache(
    file_path: Path,
    rel_path: str,
    cache_entries: dict[str, dict[str, Any]],
    *,
    use_cache: bool,
) -> tuple[str, int, str | None, list[str], list[str], bool, bool]:
    """Extract skeleton and raw imports using incremental metadata + SHA-256 cache.

    Returns (skeleton, raw_chars, error_comment, tags, raw_imports, cache_hit, cache_dirty).
    """
    ext = file_path.suffix.lower()
    if not use_cache:
        try:
            raw_bytes = file_path.read_bytes()
        except OSError as exc:
            return "", 0, f"<!-- Skipped ({type(exc).__name__}): {exc} -->", [], [], False, False
        skeleton, raw_chars, err_comment, tags, raw_imports = _parse_source_bytes(
            raw_bytes, ext, rel_path, file_path
        )
        return skeleton, raw_chars, err_comment, tags, raw_imports, False, False

    try:
        st = file_path.stat()
        mtime_ns = st.st_mtime_ns
        raw_size = st.st_size
    except OSError as exc:
        return "", 0, f"<!-- Skipped ({type(exc).__name__}): {exc} -->", [], [], False, False

    cached = cache_entries.get(rel_path)
    if isinstance(cached, dict) and cached.get("raw_size") == raw_size:
        cached_lines = cached.get("skeleton_lines")
        cached_tags = cached.get("tags")
        cached_imports = cached.get("raw_imports")
        if (
            isinstance(cached_lines, list)
            and isinstance(cached_tags, list)
            and isinstance(cached_imports, list)
        ):
            if cached.get("mtime_ns") == mtime_ns:
                skeleton = "\n".join(str(x) for x in cached_lines)
                raw_chars = int(cached.get("raw_chars", raw_size))
                err_comment = cached.get("error_comment")
                return (
                    skeleton,
                    raw_chars,
                    err_comment,
                    [str(t) for t in cached_tags],
                    [str(i) for i in cached_imports],
                    True,
                    False,
                )

            try:
                file_hash = _hash_file_sha256(file_path)
            except OSError:
                file_hash = ""
            if file_hash and file_hash == cached.get("sha256"):
                cached["mtime_ns"] = mtime_ns
                skeleton = "\n".join(str(x) for x in cached_lines)
                raw_chars = int(cached.get("raw_chars", raw_size))
                err_comment = cached.get("error_comment")
                return (
                    skeleton,
                    raw_chars,
                    err_comment,
                    [str(t) for t in cached_tags],
                    [str(i) for i in cached_imports],
                    True,
                    True,
                )

    try:
        raw_bytes = file_path.read_bytes()
    except OSError as exc:
        return "", 0, f"<!-- Skipped ({type(exc).__name__}): {exc} -->", [], [], False, False

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    skeleton, raw_chars, err_comment, tags, raw_imports = _parse_source_bytes(
        raw_bytes, ext, rel_path, file_path
    )
    cache_entries[rel_path] = {
        "skeleton_lines": skeleton.split("\n") if skeleton else [],
        "tags": tags,
        "raw_imports": raw_imports,
        "raw_size": raw_size,
        "raw_chars": raw_chars,
        "mtime_ns": mtime_ns,
        "sha256": sha256,
        "error_comment": err_comment,
    }
    return skeleton, raw_chars, err_comment, tags, raw_imports, False, True


@dataclass
class _CandidateRecord:
    """Compact extracted skeleton record held for ranking and budget emission."""

    score: int
    rel_path: str
    lang: str
    tags: tuple[str, ...]
    skeleton: str
    error_comment: str | None
    block_text: str
    raw_chars: int


def _iter_source_files(
    root: Path,
    allowed_extensions: frozenset[str] | None = None,
    *,
    respect_gitignore: bool = True,
) -> Iterator[tuple[Path, str]]:
    """Yield (file_path, posix_rel_path) while pruning ignored and .gitignore entries."""
    active_exts = (
        allowed_extensions if allowed_extensions is not None else SUPPORTED_EXTENSIONS
    )
    if root.is_file():
        if root.name != LOCAL_CACHE_FILENAME and root.suffix.lower() in active_exts:
            yield root, root.name
        return

    matcher = GitIgnoreMatcher() if respect_gitignore else None

    for dirpath_str, dirnames, filenames in os.walk(root, topdown=True):
        dirpath = Path(dirpath_str)
        rel_dir = "" if dirpath == root else dirpath.relative_to(root).as_posix()

        if matcher is not None:
            matcher.load_directory(dirpath, rel_dir)

        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in IGNORED_DIRS or d.startswith("."):
                continue
            rel_sub = f"{rel_dir}/{d}" if rel_dir else d
            if matcher is not None and matcher.should_prune_dir(rel_sub):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if fname == LOCAL_CACHE_FILENAME:
                continue
            fpath = dirpath / fname
            if fpath.suffix.lower() not in active_exts:
                continue
            rel_file = f"{rel_dir}/{fname}" if rel_dir else fname
            if matcher is not None and matcher.is_ignored(rel_file, is_dir=False):
                continue
            yield fpath, rel_file


def _subdir_bucket(rel_path: str) -> str:
    """Return top-level directory bucket (or '.') for omitted-file summary."""
    parts = rel_path.split("/")
    if len(parts) <= 1:
        return "."
    if len(parts) >= 3 and parts[0] in ("src", "apps", "packages"):
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def _format_omitted_footer(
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


def _summarize_tree_symbols(skeleton: str, lang: str) -> list[str]:
    """Extract concise 1-line symbol summaries for --format tree."""
    symbols: list[str] = []
    for raw_line in skeleton.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if lang == "python":
            if line.startswith(("class ", "def ", "async def ")):
                sig = line
                if sig.endswith(": ..."):
                    sig = sig[:-5]
                elif sig.endswith(":"):
                    sig = sig[:-1]
                symbols.append(sig)
            elif line.startswith("urlpatterns"):
                symbols.append("urlpatterns")
            elif not raw_line.startswith(" ") and "=" in line and not line.startswith(("@", '"', "'")):
                lhs = line.split("=", 1)[0].strip()
                if lhs:
                    symbols.append(lhs)
        elif lang in ("ts", "tsx", "js", "jsx"):
            if line.startswith("export "):
                head = line
                for sep in ("{", "=>", ";"):
                    if sep in head:
                        idx = head.find(sep)
                        if sep == "=>":
                            head = head[: idx + 2]
                        else:
                            head = head[:idx]
                        break
                symbols.append(" ".join(head.split()))
        elif lang == "rust":
            if line.startswith((
                "pub struct ",
                "struct ",
                "pub enum ",
                "enum ",
                "pub trait ",
                "trait ",
                "impl",
                "pub fn ",
                "pub async fn ",
                "fn ",
                "async fn ",
                "pub type ",
                "pub const ",
                "pub static ",
            )):
                head = line
                for sep in ("{", ";"):
                    if sep in head:
                        head = head[: head.find(sep)]
                        break
                symbols.append(" ".join(head.split()))

    return symbols


def _render_record_text(
    rel_path: str,
    lang: str,
    tags: list[str],
    skeleton: str,
    error_comment: str | None,
    *,
    output_format: str,
) -> str:
    """Render a single file record for markdown or tree output."""
    tag_suffix = (" " + " ".join(tags)) if tags else ""

    if output_format == "tree":
        if error_comment is not None:
            return f"`{rel_path}`{tag_suffix} -> {error_comment}\n"
        if skeleton.strip():
            symbols = _summarize_tree_symbols(skeleton, lang)
            summary = ", ".join(symbols) if symbols else skeleton.splitlines()[0].strip()
            return f"`{rel_path}`{tag_suffix} -> {summary}\n"
        if tags:
            return f"`{rel_path}`{tag_suffix}\n"
        return ""

    if error_comment is not None:
        return f"\n## `{rel_path}`{tag_suffix}\n{error_comment}\n"
    if skeleton.strip():
        return f"\n## `{rel_path}`{tag_suffix}\n```{lang}\n{skeleton}\n```\n"
    if tags:
        return f"\n## `{rel_path}`{tag_suffix}\n"
    return ""


def _emit_json_output(
    stdout: TextIO,
    *,
    display_root: str,
    records: list[_CandidateRecord],
    max_file_omitted: list[tuple[int, str, Path]],
    max_tokens: int,
    cache_hits: int,
    cache_misses: int,
) -> tuple[int, int, int]:
    """Serialize ranked records into valid JSON respecting --max-tokens."""
    included_files: list[dict[str, Any]] = []
    omitted_count = 0
    omitted_tokens = 0
    omitted_dirs: Counter[str] = Counter()
    raw_chars = 0
    emitted_files = 0
    non_empty_emitted = 0

    # Estimated overhead for outer JSON envelope
    running_chars = 360

    for rec in records:
        content = rec.error_comment if rec.error_comment is not None else rec.skeleton
        if not content.strip() and not rec.tags:
            emitted_files += 1
            raw_chars += rec.raw_chars
            continue

        file_obj: dict[str, Any] = {
            "path": rec.rel_path,
            "language": rec.lang,
            "score": rec.score,
            "tags": list(rec.tags),
            "skeleton": content,
        }
        entry_len = len(json.dumps(file_obj, ensure_ascii=False)) + 8
        projected_tokens = (running_chars + entry_len) // 4

        if non_empty_emitted == 0 or projected_tokens <= max_tokens:
            included_files.append(file_obj)
            running_chars += entry_len
            emitted_files += 1
            non_empty_emitted += 1
            raw_chars += rec.raw_chars
        else:
            omitted_count += 1
            omitted_tokens += entry_len // 4
            omitted_dirs[_subdir_bucket(rec.rel_path)] += 1

    for _, rel_path, fpath in max_file_omitted:
        omitted_count += 1
        omitted_dirs[_subdir_bucket(rel_path)] += 1
        try:
            omitted_tokens += fpath.stat().st_size // 4
        except OSError:
            pass

    top_dirs = [
        {"directory": d, "files_count": cnt}
        for d, cnt in sorted(omitted_dirs.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    ]

    raw_tokens = raw_chars // 4
    payload: dict[str, Any] = {
        "meta": {
            "root": display_root,
            "format": "json",
            "files_included": len(included_files),
            "files_omitted": omitted_count,
            "raw_tokens": raw_tokens,
            "diet_tokens": 0,
            "saved_pct": 0.0,
            "cache_hits": cache_hits,
            "cache_misses": cache_misses,
        },
        "files": included_files,
        "omitted": {
            "files_count": omitted_count,
            "estimated_tokens": omitted_tokens,
            "top_directories": top_dirs,
        },
    }

    rendered = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    diet_tokens = len(rendered) // 4
    saved_pct = round(
        ((raw_tokens - diet_tokens) / raw_tokens) * 100.0 if raw_tokens > 0 else 0.0,
        1,
    )
    payload["meta"]["diet_tokens"] = diet_tokens
    payload["meta"]["saved_pct"] = saved_pct

    final_json = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    stdout.write(final_json)
    return emitted_files, raw_chars, len(final_json)


# ---------------------------------------------------------------------------
# v2.0.0 Part A: Surgical symbol slicing, dependency graph, and Git context
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SymbolMatch:
    """Matched symbol source slice with 1-based line numbers."""

    rel_path: str
    lang: str
    symbol: str
    start_line: int
    end_line: int
    code: str


def _compute_line_offsets(source: str) -> list[int]:
    """Return 0-based byte/char offsets where each 1-based line starts."""
    offsets = [0]
    pos = source.find("\n")
    while pos != -1:
        offsets.append(pos + 1)
        pos = source.find("\n", pos + 1)
    return offsets


def _line_of(offsets: list[int], pos: int) -> int:
    """Return 1-based line number for character offset pos."""
    return bisect_right(offsets, max(0, pos))


def _line_start_of(offsets: list[int], pos: int) -> int:
    """Return character offset of the start of the line containing pos."""
    idx = bisect_right(offsets, max(0, pos)) - 1
    return offsets[max(0, idx)]


def _slice_python_symbols(
    source: str,
    rel_path: str,
    query: str,
) -> list[SymbolMatch]:
    """Extract exact source slices for Python classes, methods, or functions."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    lines = source.splitlines()
    matches: list[SymbolMatch] = []
    allow_unqualified = "." not in query

    def visit_body(body: list[ast.stmt], scope: list[str]) -> None:
        for stmt in body:
            if isinstance(stmt, ast.ClassDef):
                dotted = ".".join([*scope, stmt.name])
                if dotted == query or (allow_unqualified and stmt.name == query):
                    start = stmt.decorator_list[0].lineno if stmt.decorator_list else stmt.lineno
                    end = stmt.end_lineno or stmt.lineno
                    matches.append(
                        SymbolMatch(
                            rel_path=rel_path,
                            lang="python",
                            symbol=dotted,
                            start_line=start,
                            end_line=end,
                            code="\n".join(lines[start - 1 : end]),
                        )
                    )
                visit_body(stmt.body, [*scope, stmt.name])
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                dotted = ".".join([*scope, stmt.name])
                if dotted == query or (allow_unqualified and stmt.name == query):
                    start = stmt.decorator_list[0].lineno if stmt.decorator_list else stmt.lineno
                    end = stmt.end_lineno or stmt.lineno
                    matches.append(
                        SymbolMatch(
                            rel_path=rel_path,
                            lang="python",
                            symbol=dotted,
                            start_line=start,
                            end_line=end,
                            code="\n".join(lines[start - 1 : end]),
                        )
                    )
                if not allow_unqualified and query.startswith(dotted + "."):
                    visit_body(stmt.body, [*scope, stmt.name])

    visit_body(tree.body, [])
    return matches


def _slice_ts_class_members(
    source: str,
    offsets: list[int],
    lines: list[str],
    body_start: int,
    body_end: int,
    class_name: str,
    rel_path: str,
    lang: str,
    query: str,
) -> list[SymbolMatch]:
    """Slice matching methods or arrow properties inside a TS/JS class body."""
    matches: list[SymbolMatch] = []
    allow_unqualified = "." not in query
    idx = body_start
    n = body_end

    while idx < n:
        idx = _skip_ws_and_comments(source, idx)
        if idx >= n:
            break

        decl_start = idx
        while idx < n and source[idx] == "@":
            idx += 1
            _, idx = _read_ident(source, idx)
            idx = _skip_ws(source, idx)
            if idx < n and source[idx] == "(":
                idx = _scan_balanced(source, idx, "(", ")")
            idx = _skip_ws_and_comments(source, idx)

        if idx >= n:
            break

        # Skip member modifiers
        cur = idx
        while cur < n:
            mod, after_mod = _read_ident(source, cur)
            if mod in (
                "public",
                "private",
                "protected",
                "readonly",
                "static",
                "abstract",
                "override",
                "async",
                "get",
                "set",
            ):
                cur = _skip_ws_and_comments(source, after_mod)
            else:
                break

        member_name, after_name = _read_ident(source, cur)
        if not member_name:
            idx += 1
            continue

        scan = after_name
        has_equals = False
        end_pos = n
        matched_body = False

        while scan < n:
            scan = _skip_ws_and_comments(source, scan)
            if scan >= n:
                end_pos = n
                break
            ch = source[scan]
            if ch in ("'", '"'):
                scan = _scan_string(source, scan)
            elif ch == "`":
                scan = _scan_template(source, scan)
            elif ch == "(":
                scan = _scan_balanced(source, scan, "(", ")")
            elif ch == "<":
                scan = _scan_angle_generics(source, scan)
            elif ch == "[":
                scan = _scan_balanced(source, scan, "[", "]")
            elif ch == "{":
                prev = _last_sig_token(source, scan)
                if prev in (":", "|", "&", "=>", ",", "("):
                    scan = _scan_balanced(source, scan, "{", "}")
                else:
                    end_pos = _scan_balanced(source, scan, "{", "}")
                    matched_body = True
                    break
            elif ch == ";":
                end_pos = scan + 1
                break
            elif source.startswith("=>", scan) and has_equals:
                after_arrow = _skip_ws_and_comments(source, scan + 2)
                if after_arrow < n and source[after_arrow] == "{":
                    end_pos = _scan_balanced(source, after_arrow, "{", "}")
                    nxt = _skip_ws(source, end_pos)
                    if nxt < n and source[nxt] == ";":
                        end_pos = nxt + 1
                else:
                    end_pos = _scan_statement_end(source, after_arrow)
                matched_body = True
                break
            elif ch == "=" and not source.startswith("=>", scan) and not source.startswith("==", scan):
                has_equals = True
                scan += 1
            else:
                scan += 1

        if matched_body:
            dotted = f"{class_name}.{member_name}"
            if dotted == query or (allow_unqualified and member_name == query):
                s_line = _line_of(offsets, _line_start_of(offsets, decl_start))
                e_line = _line_of(offsets, max(decl_start, end_pos - 1))
                matches.append(
                    SymbolMatch(
                        rel_path=rel_path,
                        lang=lang,
                        symbol=dotted,
                        start_line=s_line,
                        end_line=e_line,
                        code="\n".join(lines[s_line - 1 : e_line]),
                    )
                )
        idx = max(idx + 1, end_pos)

    return matches


def _slice_ts_js_symbols(
    source: str,
    rel_path: str,
    lang: str,
    query: str,
) -> list[SymbolMatch]:
    """Extract exact source slices for TS/JS classes, methods, interfaces, types, and functions."""
    offsets = _compute_line_offsets(source)
    lines = source.splitlines()
    matches: list[SymbolMatch] = []
    allow_unqualified = "." not in query
    idx = 0
    n = len(source)

    while idx < n:
        idx = _skip_ws_and_comments(source, idx)
        if idx >= n:
            break

        decl_start = idx
        while idx < n and source[idx] == "@":
            idx += 1
            _, idx = _read_ident(source, idx)
            idx = _skip_ws(source, idx)
            if idx < n and source[idx] == "(":
                idx = _scan_balanced(source, idx, "(", ")")
            idx = _skip_ws_and_comments(source, idx)

        if idx >= n:
            break

        ch = source[idx]
        if ch in ("'", '"'):
            idx = _scan_string(source, idx)
            continue
        if ch == "`":
            idx = _scan_template(source, idx)
            continue
        if ch == "{":
            idx = _scan_balanced(source, idx, "{", "}")
            continue
        if ch == "(":
            idx = _scan_balanced(source, idx, "(", ")")
            continue
        if ch == "[":
            idx = _scan_balanced(source, idx, "[", "]")
            continue
        if ch == "/" and _prev_token_allows_regex(source, idx):
            idx = _scan_regex(source, idx)
            continue

        if not _is_ident_start(ch):
            idx += 1
            continue

        kw, after_kw = _read_ident(source, idx)
        if kw in ("export", "default", "declare", "abstract", "async"):
            cur = _skip_ws_and_comments(source, after_kw)
            while True:
                nxt_kw, after_nxt = _read_ident(source, cur)
                if nxt_kw in ("default", "declare", "abstract", "async"):
                    cur = _skip_ws_and_comments(source, after_nxt)
                else:
                    kw, after_kw = nxt_kw, after_nxt
                    break

        if kw in ("interface", "enum", "class"):
            cur = _skip_ws_and_comments(source, after_kw)
            name, after_name = _read_ident(source, cur)
            scan = after_name
            while scan < n and source[scan] != "{":
                if source[scan] == "<":
                    scan = _scan_angle_generics(source, scan)
                elif source[scan] in ("'", '"'):
                    scan = _scan_string(source, scan)
                elif source[scan] == ";":
                    break
                else:
                    scan += 1
            if scan < n and source[scan] == "{":
                end_pos = _scan_balanced(source, scan, "{", "}")
                if name and (name == query or (allow_unqualified and name == query)):
                    s_line = _line_of(offsets, _line_start_of(offsets, decl_start))
                    e_line = _line_of(offsets, max(decl_start, end_pos - 1))
                    matches.append(
                        SymbolMatch(
                            rel_path=rel_path,
                            lang=lang,
                            symbol=name,
                            start_line=s_line,
                            end_line=e_line,
                            code="\n".join(lines[s_line - 1 : e_line]),
                        )
                    )
                if kw == "class" and name:
                    matches.extend(
                        _slice_ts_class_members(
                            source,
                            offsets,
                            lines,
                            scan + 1,
                            end_pos - 1,
                            name,
                            rel_path,
                            lang,
                            query,
                        )
                    )
                idx = end_pos
            else:
                idx = after_name
            continue

        if kw == "type":
            cur = _skip_ws_and_comments(source, after_kw)
            name, after_name = _read_ident(source, cur)
            end_pos = _scan_statement_end(source, after_name)
            if name and name == query:
                s_line = _line_of(offsets, _line_start_of(offsets, decl_start))
                e_line = _line_of(offsets, max(decl_start, end_pos - 1))
                matches.append(
                    SymbolMatch(
                        rel_path=rel_path,
                        lang=lang,
                        symbol=name,
                        start_line=s_line,
                        end_line=e_line,
                        code="\n".join(lines[s_line - 1 : e_line]),
                    )
                )
            idx = end_pos
            continue

        if kw == "function":
            cur = _skip_ws_and_comments(source, after_kw)
            if cur < n and source[cur] == "*":
                cur = _skip_ws_and_comments(source, cur + 1)
            name, after_name = _read_ident(source, cur)
            sig_end, has_body = _scan_function_signature_end(source, after_name)
            end_pos = _scan_balanced(source, sig_end, "{", "}") if has_body else sig_end
            if name and name == query:
                s_line = _line_of(offsets, _line_start_of(offsets, decl_start))
                e_line = _line_of(offsets, max(decl_start, end_pos - 1))
                matches.append(
                    SymbolMatch(
                        rel_path=rel_path,
                        lang=lang,
                        symbol=name,
                        start_line=s_line,
                        end_line=e_line,
                        code="\n".join(lines[s_line - 1 : e_line]),
                    )
                )
            idx = end_pos
            continue

        if kw in ("const", "let", "var"):
            cur = _skip_ws_and_comments(source, after_kw)
            name, after_name = _read_ident(source, cur)
            end_pos = _scan_statement_end(source, after_name)
            if name and name == query:
                s_line = _line_of(offsets, _line_start_of(offsets, decl_start))
                e_line = _line_of(offsets, max(decl_start, end_pos - 1))
                matches.append(
                    SymbolMatch(
                        rel_path=rel_path,
                        lang=lang,
                        symbol=name,
                        start_line=s_line,
                        end_line=e_line,
                        code="\n".join(lines[s_line - 1 : e_line]),
                    )
                )
            idx = end_pos
            continue

        idx = after_kw

    return matches


def _extract_rs_impl_type_name(header: str) -> str:
    """Extract the target type name from a Rust `impl` header."""
    # Strip `where ...` at angle/paren depth 0
    clean = header.strip()
    angle = 0
    paren = 0
    for_pos = -1
    where_pos = -1
    i = 0
    while i < len(clean):
        ch = clean[i]
        if ch == "<":
            angle += 1
        elif ch == ">":
            if i == 0 or clean[i - 1] not in ("=", "-"):
                angle = max(0, angle - 1)
        elif ch == "(":
            paren += 1
        elif ch == ")":
            paren = max(0, paren - 1)
        elif angle == 0 and paren == 0 and _is_ident_start(ch):
            word, end_i = _read_ident(clean, i)
            if word == "for" and for_pos == -1:
                for_pos = end_i
            elif word == "where":
                where_pos = i
                break
            i = end_i
            continue
        i += 1

    target_slice = clean[:where_pos] if where_pos != -1 else clean
    if for_pos != -1:
        target_slice = target_slice[for_pos:]
    else:
        # Skip `impl` and optional `<...>`
        pos = target_slice.find("impl")
        if pos != -1:
            pos = _skip_ws(target_slice, pos + 4)
            if pos < len(target_slice) and target_slice[pos] == "<":
                pos = _scan_angle_generics(target_slice, pos)
            target_slice = target_slice[pos:]

    # Take identifier before `<` (dropping path prefixes like `crate::`)
    before_generic = target_slice.split("<", 1)[0].strip()
    ident_match = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", before_generic)
    return ident_match[-1] if ident_match else ""


def _slice_rust_symbols(
    source: str,
    rel_path: str,
    query: str,
) -> list[SymbolMatch]:
    """Extract exact source slices for Rust structs, enums, traits, impl methods, and fns."""
    offsets = _compute_line_offsets(source)
    lines = source.splitlines()
    matches: list[SymbolMatch] = []
    allow_unqualified = "." not in query
    idx = 0
    n = len(source)
    attr_start: int | None = None

    while idx < n:
        idx = _skip_rs_ws_and_comments(source, idx)
        if idx >= n:
            break

        if source.startswith("#![", idx):
            idx = _scan_rs_balanced(source, idx + 2, "[", "]")
            attr_start = None
            continue

        if source.startswith("#[", idx):
            if attr_start is None:
                attr_start = idx
            idx = _scan_rs_balanced(source, idx + 1, "[", "]")
            continue

        decl_start = attr_start if attr_start is not None else idx
        attr_start = None
        _, kw, after_kw = _consume_rs_visibility_and_mods(source, idx)

        if kw in ("struct", "enum", "trait", "fn", "type", "const", "static"):
            cur = _skip_rs_ws_and_comments(source, after_kw)
            name, after_name = _read_ident(source, cur)
            end_pos, delim = _scan_rs_to_semicolon_or_brace(source, after_name)
            item_end = _scan_rs_balanced(source, end_pos, "{", "}") if delim == "{" else end_pos
            if name and name == query:
                s_line = _line_of(offsets, _line_start_of(offsets, decl_start))
                e_line = _line_of(offsets, max(decl_start, item_end - 1))
                matches.append(
                    SymbolMatch(
                        rel_path=rel_path,
                        lang="rust",
                        symbol=name,
                        start_line=s_line,
                        end_line=e_line,
                        code="\n".join(lines[s_line - 1 : e_line]),
                    )
                )
            idx = item_end
            continue

        if kw == "impl":
            end_pos, delim = _scan_rs_to_semicolon_or_brace(source, after_kw)
            if delim == "{":
                body_end = _scan_rs_balanced(source, end_pos, "{", "}")
                type_name = _extract_rs_impl_type_name(source[idx:end_pos])
                inner_idx = end_pos + 1
                inner_attr_start: int | None = None
                while inner_idx < body_end - 1:
                    inner_idx = _skip_rs_ws_and_comments(source, inner_idx)
                    if inner_idx >= body_end - 1:
                        break
                    if source.startswith("#[", inner_idx):
                        if inner_attr_start is None:
                            inner_attr_start = inner_idx
                        inner_idx = _scan_rs_balanced(source, inner_idx + 1, "[", "]")
                        continue
                    m_start = inner_attr_start if inner_attr_start is not None else inner_idx
                    inner_attr_start = None
                    _, m_kw, m_after = _consume_rs_visibility_and_mods(source, inner_idx)
                    if m_kw == "fn":
                        m_cur = _skip_rs_ws_and_comments(source, m_after)
                        m_name, m_after_name = _read_ident(source, m_cur)
                        m_end_pos, m_delim = _scan_rs_to_semicolon_or_brace(source, m_after_name)
                        m_full_end = (
                            _scan_rs_balanced(source, m_end_pos, "{", "}")
                            if m_delim == "{"
                            else m_end_pos
                        )
                        if m_name and type_name:
                            dotted = f"{type_name}.{m_name}"
                            if dotted == query or (allow_unqualified and m_name == query):
                                s_line = _line_of(offsets, _line_start_of(offsets, m_start))
                                e_line = _line_of(offsets, max(m_start, m_full_end - 1))
                                matches.append(
                                    SymbolMatch(
                                        rel_path=rel_path,
                                        lang="rust",
                                        symbol=dotted,
                                        start_line=s_line,
                                        end_line=e_line,
                                        code="\n".join(lines[s_line - 1 : e_line]),
                                    )
                                )
                        inner_idx = m_full_end
                        continue
                    m_end_pos, m_delim = _scan_rs_to_semicolon_or_brace(
                        source, max(inner_idx + 1, m_after)
                    )
                    inner_idx = (
                        _scan_rs_balanced(source, m_end_pos, "{", "}")
                        if m_delim == "{"
                        else m_end_pos
                    )
                idx = body_end
            else:
                idx = end_pos
            continue

        end_pos, delim = _scan_rs_to_semicolon_or_brace(source, max(idx + 1, after_kw))
        idx = _scan_rs_balanced(source, end_pos, "{", "}") if delim == "{" else end_pos

    return matches


def slice_symbols_in_file(
    file_path: Path,
    rel_path: str,
    query: str,
) -> list[SymbolMatch]:
    """Read a single file and slice any symbols matching query."""
    try:
        source = file_path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []

    ext = file_path.suffix.lower()
    if ext in PYTHON_EXTENSIONS:
        return _slice_python_symbols(source, rel_path, query)
    if ext in TS_JS_EXTENSIONS:
        lang = LANG_BY_EXT.get(ext, "ts")
        return _slice_ts_js_symbols(source, rel_path, lang, query)
    if ext in RUST_EXTENSIONS:
        return _slice_rust_symbols(source, rel_path, query)
    return []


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
    """Locate and emit complete implementations for matching symbols.

    Returns 0 if one or more matches found, 1 if no symbol matched.
    """
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    display_root = target.as_posix() if target.as_posix() != "." else "."

    all_matches: list[SymbolMatch] = []
    for fpath, rel_path in _iter_source_files(
        target,
        allowed_extensions,
        respect_gitignore=respect_gitignore,
    ):
        all_matches.extend(slice_symbols_in_file(fpath, rel_path, symbol_query))

    if not all_matches:
        stderr.write(
            f"[Hydrogen] Symbol '{symbol_query}' not found in '{display_root}'.\n"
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
        stdout.write(f"# Hydrogen Symbol Slice: `{symbol_query}`\n")
        for m in all_matches:
            stdout.write(
                f"\n## `{m.rel_path}` (`L{m.start_line}-L{m.end_line}`)\n"
                f"```{m.lang}\n{m.code}\n```\n"
            )
    return 0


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

    # Absolute import checked against known source roots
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
        # Determine crate root (`.../src` or `.`)
        rel_parts = rel_path.split("/")
        crate_root = ""
        if "src" in rel_parts[:-1]:
            src_idx = len(rel_parts) - 1 - rel_parts[::-1].index("src")
            crate_root = "/".join(rel_parts[: src_idx + 1]) + "/"

        # Extract prefix before `{` or `::*` or ` as `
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


def _build_dependency_graph(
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


def _compute_blast_radius(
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


def _detect_git_changed_files(
    target: Path,
    known_files: set[str],
    err: TextIO,
) -> set[str]:
    """Detect modified/untracked or latest-commit changed files via git CLI."""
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
        err.write("[Hydrogen] Warning: git executable not available; ignoring --changed.\n")
        return set()

    if top_proc.returncode != 0 or not top_proc.stdout.strip():
        err.write("[Hydrogen] Warning: not inside a Git repository; ignoring --changed.\n")
        return set()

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
        return set()

    changed: set[str] = set()
    for p in raw_paths:
        abs_p = (repo_root / p).resolve()
        try:
            rel_p = abs_p.relative_to(target_root).as_posix()
        except ValueError:
            continue
        if rel_p in known_files:
            changed.add(rel_p)
    return changed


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

    discovered = [
        (rel_path, fpath)
        for fpath, rel_path in _iter_source_files(
            target,
            allowed_extensions,
            respect_gitignore=respect_gitignore,
        )
    ]
    known_files = {rel for rel, _ in discovered}

    cache_path = _resolve_cache_path(target, local_cache=local_cache)
    cache_entries = _load_cache(cache_path) if use_cache else {}
    raw_imports_by_file: dict[str, list[str]] = {}
    cache_dirty = False

    for rel_path, fpath in discovered:
        _, _, _, _, raw_imports, _, dirty = _extract_file_with_cache(
            fpath,
            rel_path,
            cache_entries,
            use_cache=use_cache,
        )
        raw_imports_by_file[rel_path] = raw_imports
        if dirty:
            cache_dirty = True

    if use_cache and cache_dirty:
        _save_cache_atomic(cache_path, cache_entries)

    depends_on, direct_reverse = _build_dependency_graph(discovered, raw_imports_by_file)

    if deps_arg != "__ALL__":
        norm_target = deps_arg.replace("\\", "/").lstrip("./")
        if norm_target not in known_files:
            # Try resolving relative to CWD vs target root
            candidate = Path(deps_arg).resolve()
            base_root = (target.parent if target.is_file() else target).resolve()
            try:
                rel_cand = candidate.relative_to(base_root).as_posix()
                if rel_cand in known_files:
                    norm_target = rel_cand
            except ValueError:
                pass

        if norm_target not in known_files:
            stderr.write(
                f"[Hydrogen] Error: dependency target '{deps_arg}' not found in scanned files.\n"
            )
            return 1

        direct = depends_on.get(norm_target, [])
        blast = _compute_blast_radius(norm_target, direct_reverse)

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
            stdout.write(f"# Hydrogen Dependency Graph: `{norm_target}`\n\n")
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

    # Full repo dependency summary
    file_entries: list[dict[str, Any]] = []
    for rel_path in sorted(known_files):
        direct = depends_on.get(rel_path, [])
        blast = _compute_blast_radius(rel_path, direct_reverse)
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
        stdout.write(f"# Hydrogen Dependency Graph: `{display_root}`\n")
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


def run_extraction(
    target: Path,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    focus_keywords: tuple[str, ...] = (),
    respect_gitignore: bool = True,
    output_format: str = "markdown",
    use_cache: bool = True,
    local_cache: bool = False,
    changed_only_boost: bool = False,
    out: TextIO | None = None,
    err: TextIO | None = None,
    show_stats: bool = False,
    allowed_extensions: frozenset[str] | None = None,
) -> tuple[int, int, int]:
    """Rank, cache, budget, and emit skeleton extraction for target path.

    Returns (emitted_file_count, emitted_raw_chars, diet_chars).
    """
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr

    if output_format not in VALID_FORMATS:
        stderr.write(f"[Hydrogen] Error: unsupported format '{output_format}'.\n")
        return 0, 0, 0

    if not target.exists():
        stderr.write(f"[Hydrogen] Path not found: {target.as_posix()}\n")
        return 0, 0, 0

    display_root = target.as_posix() if target.as_posix() != "." else "."

    cache_path = _resolve_cache_path(target, local_cache=local_cache)
    cache_entries: dict[str, dict[str, Any]] = (
        _load_cache(cache_path) if use_cache else {}
    )
    cache_hits = 0
    cache_misses = 0
    cache_dirty = False

    # Stage 1: Collect candidate paths (lightweight strings only).
    raw_discovered = [
        (rel_path, fpath)
        for fpath, rel_path in _iter_source_files(
            target,
            allowed_extensions,
            respect_gitignore=respect_gitignore,
        )
    ]
    known_files = {rel for rel, _ in raw_discovered}

    changed_files: set[str] = set()
    blast_1hop_files: set[str] = set()
    prefetched_raw_imports: dict[str, list[str]] = {}
    prefetched_extracts: dict[str, tuple[str, int, str | None, list[str], list[str]]] = {}

    if changed_only_boost:
        changed_files = _detect_git_changed_files(target, known_files, stderr)
        if changed_files:
            for rel_path, fpath in raw_discovered:
                skel, f_raw, err_c, f_tags, r_imp, hit, dirty = _extract_file_with_cache(
                    fpath,
                    rel_path,
                    cache_entries,
                    use_cache=use_cache,
                )
                if hit:
                    cache_hits += 1
                else:
                    cache_misses += 1
                if dirty:
                    cache_dirty = True
                prefetched_raw_imports[rel_path] = r_imp
                prefetched_extracts[rel_path] = (skel, f_raw, err_c, f_tags, r_imp)

            _, direct_reverse = _build_dependency_graph(raw_discovered, prefetched_raw_imports)
            for ch in changed_files:
                for dep in direct_reverse.get(ch, ()):
                    if dep not in changed_files:
                        blast_1hop_files.add(dep)

    discovered: list[tuple[int, str, Path]] = []
    for rel_path, fpath in raw_discovered:
        extra = 0
        if rel_path in changed_files:
            extra = 2000
        elif rel_path in blast_1hop_files:
            extra = 800
        path_score = score_file(rel_path, (), "", focus_keywords, extra_boost=extra)
        discovered.append((path_score, rel_path, fpath))

    discovered.sort(key=lambda item: (-item[0], item[1]))

    selected_paths = discovered[:max_files]
    max_file_omitted = discovered[max_files:]

    # Stage 2: Extract skeletons one file at a time (or load from incremental cache).
    records: list[_CandidateRecord] = []
    for _, rel_path, fpath in selected_paths:
        lang = LANG_BY_EXT.get(fpath.suffix.lower(), "")
        if rel_path in prefetched_extracts:
            skeleton, file_raw_chars, error_comment, tags, _ = prefetched_extracts[rel_path]
            tags = list(tags)
        else:
            skeleton, file_raw_chars, error_comment, tags, _, hit, dirty = (
                _extract_file_with_cache(
                    fpath,
                    rel_path,
                    cache_entries,
                    use_cache=use_cache,
                )
            )
            if hit:
                cache_hits += 1
            else:
                cache_misses += 1
            if dirty:
                cache_dirty = True

        extra = 0
        if rel_path in changed_files:
            extra = 2000
            _add_tag(tags, "[Git Changed]")
        elif rel_path in blast_1hop_files:
            extra = 800
            _add_tag(tags, "[Changed Dependent]")

        block_text = _render_record_text(
            rel_path,
            lang,
            tags,
            skeleton,
            error_comment,
            output_format=output_format,
        )
        final_score = score_file(
            rel_path, tags, skeleton, focus_keywords, extra_boost=extra
        )
        records.append(
            _CandidateRecord(
                score=final_score,
                rel_path=rel_path,
                lang=lang,
                tags=tuple(tags),
                skeleton=skeleton,
                error_comment=error_comment,
                block_text=block_text,
                raw_chars=file_raw_chars,
            )
        )

    if use_cache and cache_dirty:
        _save_cache_atomic(cache_path, cache_entries)

    records.sort(key=lambda rec: (-rec.score, rec.rel_path))

    # Stage 3: Format and enforce --max-tokens budget.
    if output_format == "json":
        emitted_files, raw_chars, diet_chars = _emit_json_output(
            stdout,
            display_root=display_root,
            records=records,
            max_file_omitted=max_file_omitted,
            max_tokens=max_tokens,
            cache_hits=cache_hits,
            cache_misses=cache_misses,
        )
    else:
        diet_chars = 0
        raw_chars = 0
        emitted_files = 0
        omitted_count = 0
        omitted_tokens = 0
        omitted_dirs: Counter[str] = Counter()

        def emit(text: str) -> None:
            nonlocal diet_chars
            stdout.write(text)
            diet_chars += len(text)

        header = (
            f"# Hydrogen Tree: `{display_root}`\n\n"
            if output_format == "tree"
            else f"# Hydrogen Skeleton: `{display_root}`\n"
        )
        emit(header)
        non_empty_emitted = 0

        for rec in records:
            if not rec.block_text:
                emitted_files += 1
                raw_chars += rec.raw_chars
                continue

            projected_tokens = (diet_chars + len(rec.block_text)) // 4
            if non_empty_emitted == 0 or projected_tokens <= max_tokens:
                emit(rec.block_text)
                emitted_files += 1
                non_empty_emitted += 1
                raw_chars += rec.raw_chars
            else:
                omitted_count += 1
                omitted_tokens += len(rec.block_text) // 4
                omitted_dirs[_subdir_bucket(rec.rel_path)] += 1

        for _, rel_path, fpath in max_file_omitted:
            omitted_count += 1
            omitted_dirs[_subdir_bucket(rel_path)] += 1
            try:
                omitted_tokens += fpath.stat().st_size // 4
            except OSError:
                pass

        if omitted_count > 0:
            emit(_format_omitted_footer(omitted_count, omitted_tokens, omitted_dirs))

    if show_stats:
        raw_tokens = raw_chars // 4
        diet_tokens = diet_chars // 4
        saved_pct = (
            ((raw_tokens - diet_tokens) / raw_tokens) * 100.0
            if raw_tokens > 0
            else 0.0
        )
        stderr.write(
            f"[Hydrogen] Files: {emitted_files} | "
            f"Raw tokens: {raw_tokens} | "
            f"Diet tokens: {diet_tokens} | "
            f"Saved: {saved_pct:.1f}% | "
            f"Cache: {cache_hits} hits, {cache_misses} misses\n"
        )

    return emitted_files, raw_chars, diet_chars


def build_parser(*, prog: str = "extract_skeleton.py") -> argparse.ArgumentParser:
    """Create the CLI argument parser for Hydrogen."""
    parser = argparse.ArgumentParser(
        prog=prog,
        description="Hydrogen: zero-dependency AST & structural skeleton extractor.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target file or directory to scan (default: '.').",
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
        help="Store incremental cache at <target>/.hydrogen_cache.json instead of OS temp dir.",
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
        help="Print token compression and cache statistics to stderr.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"hydrogen {VERSION}",
    )
    return parser


def main(argv: list[str] | None = None, *, prog: str = "extract_skeleton.py") -> int:
    """CLI entrypoint."""
    parser = build_parser(prog=prog)
    args = parser.parse_args(argv)
    target = Path(args.path)
    if not target.exists():
        sys.stderr.write(f"[Hydrogen] Error: target '{target.as_posix()}' does not exist.\n")
        return 1

    allowed_extensions: frozenset[str] | None = None
    if args.lang is not None:
        try:
            allowed_extensions = parse_lang_filter(args.lang)
        except ValueError as exc:
            sys.stderr.write(f"[Hydrogen] Error: {exc}\n")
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
        max_files=max(0, args.max_files),
        max_tokens=max(1, args.max_tokens),
        focus_keywords=parse_focus_keywords(args.focus),
        respect_gitignore=not args.no_gitignore,
        output_format=args.format,
        use_cache=not args.no_cache,
        local_cache=args.local_cache,
        changed_only_boost=args.changed,
        show_stats=args.stats,
        allowed_extensions=allowed_extensions,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
