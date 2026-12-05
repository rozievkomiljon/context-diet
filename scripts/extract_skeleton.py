#!/usr/bin/env python3
"""Hydrogen: Zero-dependency AST & structural skeleton extractor CLI."""

from __future__ import annotations

import argparse
import ast
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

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


def _extract_file_skeleton(
    file_path: Path,
    rel_path: str = "",
) -> tuple[str, int, str | None, list[str]]:
    """Read a single file and extract its structural skeleton and framework tags.

    Returns (skeleton_text, raw_char_count, error_comment, tags).
    """
    try:
        source = file_path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        return "", 0, f"<!-- Skipped ({type(exc).__name__}): {exc} -->", []

    raw_chars = len(source)
    ext = file_path.suffix.lower()

    if ext in PYTHON_EXTENSIONS:
        try:
            skeleton, tags = extract_python_skeleton_with_tags(source)
        except SyntaxError as exc:
            msg = exc.msg or "invalid syntax"
            loc = f"line {exc.lineno}" if exc.lineno else "unknown line"
            return "", raw_chars, f"<!-- SyntaxError: {msg} ({loc}) -->", []
        return skeleton, raw_chars, None, tags

    if ext in TS_JS_EXTENSIONS:
        skeleton = extract_ts_js_skeleton(source)
        tags = _detect_nextjs_tags(rel_path or file_path.name, file_path)
        return skeleton, raw_chars, None, tags

    if ext in RUST_EXTENSIONS:
        skeleton, tags = extract_rust_skeleton_with_tags(source)
        return skeleton, raw_chars, None, tags

    return "", raw_chars, None, []


def _iter_source_files(
    root: Path,
    allowed_extensions: frozenset[str] | None = None,
) -> Iterator[Path]:
    """Generator yielding supported source files while pruning ignored directories."""
    active_exts = (
        allowed_extensions if allowed_extensions is not None else SUPPORTED_EXTENSIONS
    )
    if root.is_file():
        if root.suffix.lower() in active_exts:
            yield root
        return

    for dirpath, dirnames, filenames in os.walk(root, topdown=True):
        dirnames[:] = sorted(
            d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".")
        )
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            if fpath.suffix.lower() in active_exts:
                yield fpath


def run_extraction(
    target: Path,
    *,
    max_files: int = 150,
    out: TextIO | None = None,
    err: TextIO | None = None,
    show_stats: bool = False,
    allowed_extensions: frozenset[str] | None = None,
) -> tuple[int, int, int]:
    """Stream skeleton extraction for target path and return (files, raw_chars, diet_chars)."""
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr

    diet_chars = 0
    raw_chars = 0
    file_count = 0

    def emit(text: str) -> None:
        nonlocal diet_chars
        stdout.write(text)
        diet_chars += len(text)

    if not target.exists():
        stderr.write(f"[Hydrogen] Path not found: {target.as_posix()}\n")
        return 0, 0, 0

    display_root = target.as_posix() if target.as_posix() != "." else "."
    emit(f"# Hydrogen Skeleton: `{display_root}`\n")

    is_single_file = target.is_file()

    for fpath in _iter_source_files(target, allowed_extensions):
        if file_count >= max_files:
            break

        file_count += 1
        rel_path = (
            fpath.name
            if is_single_file
            else fpath.relative_to(target).as_posix()
        )
        lang = LANG_BY_EXT.get(fpath.suffix.lower(), "")

        skeleton, file_raw_chars, error_comment, tags = _extract_file_skeleton(
            fpath,
            rel_path,
        )
        raw_chars += file_raw_chars
        tag_suffix = (" " + " ".join(tags)) if tags else ""

        if error_comment is not None:
            emit(f"\n## `{rel_path}`{tag_suffix}\n{error_comment}\n")
        elif skeleton.strip():
            emit(f"\n## `{rel_path}`{tag_suffix}\n```{lang}\n{skeleton}\n```\n")
        elif tags:
            emit(f"\n## `{rel_path}`{tag_suffix}\n")

    if show_stats:
        raw_tokens = raw_chars // 4
        diet_tokens = diet_chars // 4
        saved_pct = (
            ((raw_tokens - diet_tokens) / raw_tokens) * 100.0
            if raw_tokens > 0
            else 0.0
        )
        stderr.write(
            f"[Hydrogen] Files: {file_count} | "
            f"Raw tokens: {raw_tokens} | "
            f"Diet tokens: {diet_tokens} | "
            f"Saved: {saved_pct:.1f}%\n"
        )

    return file_count, raw_chars, diet_chars


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for Hydrogen."""
    parser = argparse.ArgumentParser(
        prog="extract_skeleton.py",
        description="Hydrogen: zero-dependency AST & structural skeleton extractor.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target file or directory to scan (default: '.').",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        default=150,
        help="Maximum number of source files to process (default: 150).",
    )
    parser.add_argument(
        "--lang",
        type=str,
        default=None,
        help="Comma-separated language filters (e.g. py,ts,rs or python,rust).",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print token compression statistics to stderr.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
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

    run_extraction(
        target,
        max_files=max(0, args.max_files),
        show_stats=args.stats,
        allowed_extensions=allowed_extensions,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
