"""Python AST skeleton extractor, framework detector, import extractor, and symbol slicer."""

from __future__ import annotations

import ast

from context_diet.models import MAX_PREVIEW_LEN, SymbolLocation, SymbolMatch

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


def add_tag(tags: list[str], tag: str) -> None:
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
                add_tag(tags, "[FastAPI Routes]")


def _detect_py_class_tags(bases: list[str], tags: list[str]) -> None:
    """Detect Django Model and DRF Serializer base classes."""
    for base in bases:
        if base == "models.Model" or base.endswith(".Model") or base in (
            "AbstractUser",
            "AbstractBaseUser",
        ):
            add_tag(tags, "[Django Models]")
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
            add_tag(tags, "[DRF Serializers]")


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
                add_tag(tags, "[Django URLs]")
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
                    add_tag(tags, "[Django URLs]")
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


def extract_python_raw_imports(tree: ast.AST) -> list[str]:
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


def extract_python_symbol_locations(tree: ast.AST) -> list[SymbolLocation]:
    """Extract verified top-level and class-member line ranges from a Python AST."""
    locations: list[SymbolLocation] = []
    if not isinstance(tree, ast.Module):
        return locations

    def visit(body: list[ast.stmt], scope: list[str]) -> None:
        for stmt in body:
            if isinstance(stmt, ast.ClassDef):
                dotted = ".".join([*scope, stmt.name])
                start = stmt.decorator_list[0].lineno if stmt.decorator_list else stmt.lineno
                end = stmt.end_lineno or stmt.lineno
                locations.append(SymbolLocation(name=dotted, start_line=start, end_line=end))
                visit(stmt.body, [*scope, stmt.name])
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                dotted = ".".join([*scope, stmt.name])
                start = stmt.decorator_list[0].lineno if stmt.decorator_list else stmt.lineno
                end = stmt.end_lineno or stmt.lineno
                locations.append(SymbolLocation(name=dotted, start_line=start, end_line=end))

    visit(tree.body, [])
    return locations


def extract_python_from_tree(tree: ast.Module) -> tuple[str, list[str], list[str], list[SymbolLocation]]:
    """Extract (skeleton, tags, raw_imports, symbol_locations) from a parsed AST."""
    lines: list[str] = []
    tags: list[str] = []

    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            _extract_py_assign(stmt, "", lines, class_scope=False, tags=tags)
        elif isinstance(stmt, ast.AnnAssign):
            _extract_py_annassign(stmt, "", lines, class_scope=False, tags=tags)
        elif isinstance(stmt, ast.AugAssign):
            if isinstance(stmt.target, ast.Name) and stmt.target.id == "urlpatterns":
                add_tag(tags, "[Django URLs]")
                _extract_django_urlpatterns(stmt.value, lines, augmented=True)
        elif isinstance(stmt, ast.ClassDef):
            _extract_py_class(stmt, "", lines, tags=tags)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _extract_py_function(stmt, "", lines, tags=tags)

    raw_imports = extract_python_raw_imports(tree)
    locations = extract_python_symbol_locations(tree)
    return "\n".join(lines), tags, raw_imports, locations


def extract_python_skeleton_with_tags(source: str) -> tuple[str, list[str]]:
    """Parse Python source with ast and return (skeleton_text, framework_tags)."""
    tree = ast.parse(source)
    skeleton, tags, _, _ = extract_python_from_tree(tree)
    return skeleton, tags


def extract_python_skeleton(source: str) -> str:
    """Parse Python source with ast and return a compact structural skeleton."""
    skeleton, _ = extract_python_skeleton_with_tags(source)
    return skeleton


def slice_python_symbols(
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
