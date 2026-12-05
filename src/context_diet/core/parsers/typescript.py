"""TypeScript/JavaScript lexical skeleton extractor, Next.js detector, import extractor, and symbol slicer."""

from __future__ import annotations

import re
from bisect import bisect_right
from pathlib import Path

from context_diet.models import MAX_PREVIEW_LEN, SymbolLocation, SymbolMatch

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

_NEXTJS_SPECIAL_STEMS: dict[str, str] = {
    "page": "Next.js Page",
    "layout": "Next.js Layout",
    "route": "Next.js API Route",
    "loading": "Next.js Loading",
    "error": "Next.js Error",
    "middleware": "Next.js Middleware",
}

_TS_IMPORT_RE = re.compile(
    r"""(?:import|export)\s+(?:[\s\S]*?\s+from\s+)?['"]([^'"]+)['"]"""
    r"""|require\(\s*['"]([^'"]+)['"]\s*\)"""
)


def _truncate_preview(raw: str, limit: int = MAX_PREVIEW_LEN) -> str:
    compact = " ".join(raw.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def compute_line_offsets(source: str) -> list[int]:
    """Return 0-based character offsets where each 1-based line starts."""
    offsets = [0]
    pos = source.find("\n")
    while pos != -1:
        offsets.append(pos + 1)
        pos = source.find("\n", pos + 1)
    return offsets


def line_of(offsets: list[int], pos: int) -> int:
    """Return 1-based line number for character offset pos."""
    return bisect_right(offsets, max(0, pos))


def line_start_of(offsets: list[int], pos: int) -> int:
    """Return character offset of the start of the line containing pos."""
    idx = bisect_right(offsets, max(0, pos)) - 1
    return offsets[max(0, idx)]


def is_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch in ("_", "$")


def is_ident_part(ch: str) -> bool:
    return ch.isalnum() or ch in ("_", "$")


def skip_ws(src: str, idx: int) -> int:
    n = len(src)
    while idx < n and src[idx].isspace():
        idx += 1
    return idx


def skip_ws_and_comments(src: str, idx: int) -> int:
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


def scan_string(src: str, idx: int) -> int:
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


def scan_regex(src: str, idx: int) -> int:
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


def scan_template(src: str, idx: int) -> int:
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
            idx = scan_balanced(src, idx + 1, "{", "}")
        else:
            idx += 1
    return n


def prev_token_allows_regex(src: str, slash_idx: int) -> bool:
    """Heuristic check for whether '/' at slash_idx begins a regex literal."""
    j = slash_idx - 1
    while j >= 0 and src[j].isspace():
        j -= 1
    if j < 0:
        return True
    ch = src[j]
    if ch in _REGEX_PREV_CHARS:
        return True
    if is_ident_part(ch):
        k = j
        while k >= 0 and is_ident_part(src[k]):
            k -= 1
        word = src[k + 1 : j + 1]
        return word in _REGEX_PREV_KEYWORDS
    return False


def scan_balanced(src: str, idx: int, open_ch: str, close_ch: str) -> int:
    """Advance past balanced delimiters starting at open_ch."""
    n = len(src)
    depth = 0
    while idx < n:
        ch = src[idx]
        if ch in ("'", '"'):
            idx = scan_string(src, idx)
        elif ch == "`":
            idx = scan_template(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            end = src.find("*/", idx + 2)
            idx = n if end == -1 else end + 2
        elif ch == "/" and prev_token_allows_regex(src, idx):
            idx = scan_regex(src, idx)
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


def scan_angle_generics(src: str, idx: int) -> int:
    """Advance past a TypeScript generic list '<...>' starting at idx."""
    n = len(src)
    depth = 0
    while idx < n:
        ch = src[idx]
        if ch in ("'", '"'):
            idx = scan_string(src, idx)
        elif ch == "`":
            idx = scan_template(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            end = src.find("*/", idx + 2)
            idx = n if end == -1 else end + 2
        elif ch == "(":
            idx = scan_balanced(src, idx, "(", ")")
        elif ch == "{":
            idx = scan_balanced(src, idx, "{", "}")
        elif ch == "[":
            idx = scan_balanced(src, idx, "[", "]")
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


def read_ident(src: str, idx: int) -> tuple[str, int]:
    """Read an identifier starting at idx; returns (ident, next_idx)."""
    n = len(src)
    if idx >= n or not is_ident_start(src[idx]):
        return "", idx
    end = idx + 1
    while end < n and is_ident_part(src[end]):
        end += 1
    return src[idx:end], end


def last_sig_token(src: str, before_idx: int) -> str:
    """Return the last non-whitespace character or '=>' before before_idx."""
    j = before_idx - 1
    while j >= 0 and src[j].isspace():
        j -= 1
    if j < 0:
        return ""
    if j >= 1 and src[j - 1 : j + 1] == "=>":
        return "=>"
    return src[j]


def scan_function_signature_end(src: str, idx: int) -> tuple[int, bool]:
    """Scan past function parameters and optional return type."""
    n = len(src)
    while idx < n:
        idx = skip_ws_and_comments(src, idx)
        if idx >= n:
            return n, False
        ch = src[idx]
        if ch == "(":
            idx = scan_balanced(src, idx, "(", ")")
        elif ch == "<":
            idx = scan_angle_generics(src, idx)
        elif ch == "[":
            idx = scan_balanced(src, idx, "[", "]")
        elif ch == "{":
            prev = last_sig_token(src, idx)
            if prev in (":", "|", "&", "=>", ",", "("):
                idx = scan_balanced(src, idx, "{", "}")
            else:
                return idx, True
        elif ch == ";":
            return idx + 1, False
        else:
            idx += 1
    return n, False


def scan_statement_end(src: str, idx: int) -> int:
    """Scan until ';' or newline boundary at depth 0 (for type aliases / expressions)."""
    n = len(src)
    brace = 0
    paren = 0
    bracket = 0

    while idx < n:
        ch = src[idx]
        if ch in ("'", '"'):
            idx = scan_string(src, idx)
        elif ch == "`":
            idx = scan_template(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = n if nl == -1 else nl + 1
        elif src.startswith("/*", idx):
            end = src.find("*/", idx + 2)
            idx = n if end == -1 else end + 2
        elif ch == "/" and prev_token_allows_regex(src, idx):
            idx = scan_regex(src, idx)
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
        elif ch == ";" and brace == 0 and paren == 0 and bracket == 0:
            return idx + 1
        elif ch == "\n" and brace == 0 and paren == 0 and bracket == 0:
            nxt = skip_ws_and_comments(src, idx + 1)
            if nxt >= n:
                return idx
            ident, _ = read_ident(src, nxt)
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
        idx = skip_ws_and_comments(body_src, idx)
        if idx >= n:
            break

        start = idx
        while idx < n and body_src[idx] == "@":
            idx += 1
            _, idx = read_ident(body_src, idx)
            idx = skip_ws(body_src, idx)
            if idx < n and body_src[idx] == "(":
                idx = scan_balanced(body_src, idx, "(", ")")
            idx = skip_ws_and_comments(body_src, idx)

        if idx >= n:
            break

        has_equals = False
        while idx < n:
            idx = skip_ws_and_comments(body_src, idx)
            if idx >= n:
                break
            ch = body_src[idx]
            if ch in ("'", '"'):
                idx = scan_string(body_src, idx)
            elif ch == "`":
                idx = scan_template(body_src, idx)
            elif ch == "(":
                idx = scan_balanced(body_src, idx, "(", ")")
            elif ch == "<":
                idx = scan_angle_generics(body_src, idx)
            elif ch == "[":
                idx = scan_balanced(body_src, idx, "[", "]")
            elif ch == "{":
                prev = last_sig_token(body_src, idx)
                if prev in (":", "|", "&", "=>", ",", "("):
                    idx = scan_balanced(body_src, idx, "{", "}")
                else:
                    sig = " ".join(body_src[start:idx].split())
                    if sig:
                        members.append(f"  {sig} {{ /* ... */ }}")
                    idx = scan_balanced(body_src, idx, "{", "}")
                    break
            elif ch == ";":
                raw_member = " ".join(body_src[start:idx].split())
                if raw_member:
                    members.append(f"  {raw_member};")
                idx += 1
                break
            elif body_src.startswith("=>", idx) and has_equals:
                arrow_end = idx + 2
                after_arrow = skip_ws_and_comments(body_src, arrow_end)
                sig = " ".join(body_src[start:arrow_end].split())
                if after_arrow < n and body_src[after_arrow] == "{":
                    members.append(f"  {sig} {{ /* ... */ }};")
                    idx = scan_balanced(body_src, after_arrow, "{", "}")
                    nxt = skip_ws(body_src, idx)
                    if nxt < n and body_src[nxt] == ";":
                        idx = nxt + 1
                else:
                    members.append(f"  {sig} /* ... */;")
                    idx = scan_statement_end(body_src, after_arrow)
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


def _find_top_level_operator(src: str, start: int, end: int, op: str) -> int | None:
    """Find '=' or '=>' at brace/paren/bracket/angle depth 0 inside src[start:end]."""
    idx = start
    paren = 0
    brace = 0
    bracket = 0
    angle = 0

    while idx < end:
        ch = src[idx]
        if ch in ("'", '"'):
            idx = scan_string(src, idx)
        elif ch == "`":
            idx = scan_template(src, idx)
        elif src.startswith("//", idx):
            nl = src.find("\n", idx + 2)
            idx = end if nl == -1 else min(end, nl + 1)
        elif src.startswith("/*", idx):
            close = src.find("*/", idx + 2)
            idx = end if close == -1 else min(end, close + 2)
        elif ch == "/" and prev_token_allows_regex(src, idx):
            idx = scan_regex(src, idx)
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


def extract_ts_js_skeleton(source: str) -> str:
    """Extract exported interfaces, types, enums, classes, functions, and arrow functions."""
    blocks: list[str] = []
    idx = 0
    n = len(source)

    while idx < n:
        idx = skip_ws_and_comments(source, idx)
        if idx >= n:
            break

        ch = source[idx]
        if ch in ("'", '"'):
            idx = scan_string(source, idx)
            continue
        if ch == "`":
            idx = scan_template(source, idx)
            continue
        if ch == "{":
            idx = scan_balanced(source, idx, "{", "}")
            continue
        if ch == "(":
            idx = scan_balanced(source, idx, "(", ")")
            continue
        if ch == "[":
            idx = scan_balanced(source, idx, "[", "]")
            continue
        if ch == "/" and prev_token_allows_regex(source, idx):
            idx = scan_regex(source, idx)
            continue

        if not is_ident_start(ch):
            idx += 1
            continue

        ident, next_idx = read_ident(source, idx)
        if ident != "export":
            idx = next_idx
            continue

        export_start = idx
        cur = skip_ws_and_comments(source, next_idx)
        kw, after_kw = read_ident(source, cur)

        if kw in ("default", "declare"):
            cur = skip_ws_and_comments(source, after_kw)
            kw, after_kw = read_ident(source, cur)

        if kw in ("interface", "enum"):
            scan = after_kw
            while scan < n and source[scan] != "{":
                if source[scan] == "<":
                    scan = scan_angle_generics(source, scan)
                elif source[scan] == ";":
                    break
                else:
                    scan += 1
            if scan < n and source[scan] == "{":
                end_idx = scan_balanced(source, scan, "{", "}")
                blocks.append(source[export_start:end_idx].strip())
                idx = end_idx
            else:
                end_idx = scan_statement_end(source, after_kw)
                blocks.append(source[export_start:end_idx].strip())
                idx = end_idx
            continue

        if kw == "type":
            end_idx = scan_statement_end(source, after_kw)
            blocks.append(source[export_start:end_idx].strip())
            idx = end_idx
            continue

        if kw == "abstract":
            cur2 = skip_ws_and_comments(source, after_kw)
            kw2, after_kw2 = read_ident(source, cur2)
            if kw2 == "class":
                kw, after_kw = kw2, after_kw2

        if kw == "class":
            scan = after_kw
            while scan < n and source[scan] != "{":
                if source[scan] == "<":
                    scan = scan_angle_generics(source, scan)
                elif source[scan] in ("'", '"'):
                    scan = scan_string(source, scan)
                else:
                    scan += 1
            if scan < n and source[scan] == "{":
                header = " ".join(source[export_start:scan].split())
                body_end = scan_balanced(source, scan, "{", "}")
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
            cur2 = skip_ws_and_comments(source, after_kw)
            kw2, after_kw2 = read_ident(source, cur2)
            if kw2 == "function":
                kw, after_kw = kw2, after_kw2

        if kw == "function":
            sig_end, has_body = scan_function_signature_end(source, after_kw)
            sig = " ".join(source[export_start:sig_end].split())
            if has_body:
                blocks.append(f"{sig} {{ /* ... */ }}")
                idx = scan_balanced(source, sig_end, "{", "}")
            else:
                blocks.append(sig)
                idx = sig_end
            continue

        if kw == "const":
            cur2 = skip_ws_and_comments(source, after_kw)
            const_kw, after_const_kw = read_ident(source, cur2)
            if const_kw == "enum":
                scan = after_const_kw
                while scan < n and source[scan] != "{":
                    scan += 1
                if scan < n and source[scan] == "{":
                    end_idx = scan_balanced(source, scan, "{", "}")
                    blocks.append(source[export_start:end_idx].strip())
                    idx = end_idx
                    continue

            stmt_end = scan_statement_end(source, after_kw)
            eq_pos = _find_top_level_operator(source, after_const_kw, stmt_end, "=")
            arrow_idx = (
                _find_top_level_operator(source, eq_pos + 1, stmt_end, "=>")
                if eq_pos is not None
                else None
            )
            if arrow_idx is not None:
                sig = " ".join(source[export_start : arrow_idx + 2].split())
                after_arrow = skip_ws_and_comments(source, arrow_idx + 2)
                if after_arrow < n and source[after_arrow] == "{":
                    blocks.append(f"{sig} {{ /* ... */ }};")
                    idx = scan_balanced(source, after_arrow, "{", "}")
                    nxt = skip_ws(source, idx)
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


def detect_nextjs_tags(rel_path: str, file_path: Path) -> list[str]:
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


def strip_c_comments(source: str) -> str:
    """Replace // and /* ... */ comments with spaces while preserving strings and newlines."""
    out: list[str] = []
    idx = 0
    n = len(source)
    while idx < n:
        ch = source[idx]
        if ch in ("'", '"'):
            end = scan_string(source, idx)
            out.append(source[idx:end])
            idx = end
        elif ch == "`":
            end = scan_template(source, idx)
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


def extract_ts_js_raw_imports(source: str) -> list[str]:
    """Extract raw TS/JS static import and require specifiers."""
    clean = strip_c_comments(source)
    specs: list[str] = []
    for match in _TS_IMPORT_RE.finditer(clean):
        spec = match.group(1) or match.group(2)
        if spec:
            specs.append(f"js:{spec}")
    return specs


def _scan_ts_class_members(
    source: str,
    offsets: list[int],
    lines: list[str],
    body_start: int,
    body_end: int,
    class_name: str,
    rel_path: str,
    lang: str,
    query: str | None,
) -> list[SymbolMatch]:
    matches: list[SymbolMatch] = []
    allow_unqualified = query is None or "." not in query
    idx = body_start
    n = body_end

    while idx < n:
        idx = skip_ws_and_comments(source, idx)
        if idx >= n:
            break

        decl_start = idx
        while idx < n and source[idx] == "@":
            idx += 1
            _, idx = read_ident(source, idx)
            idx = skip_ws(source, idx)
            if idx < n and source[idx] == "(":
                idx = scan_balanced(source, idx, "(", ")")
            idx = skip_ws_and_comments(source, idx)

        if idx >= n:
            break

        cur = idx
        while cur < n:
            mod, after_mod = read_ident(source, cur)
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
                cur = skip_ws_and_comments(source, after_mod)
            else:
                break

        member_name, after_name = read_ident(source, cur)
        if not member_name:
            idx += 1
            continue

        scan = after_name
        has_equals = False
        end_pos = n
        matched_body = False

        while scan < n:
            scan = skip_ws_and_comments(source, scan)
            if scan >= n:
                end_pos = n
                break
            ch = source[scan]
            if ch in ("'", '"'):
                scan = scan_string(source, scan)
            elif ch == "`":
                scan = scan_template(source, scan)
            elif ch == "(":
                scan = scan_balanced(source, scan, "(", ")")
            elif ch == "<":
                scan = scan_angle_generics(source, scan)
            elif ch == "[":
                scan = scan_balanced(source, scan, "[", "]")
            elif ch == "{":
                prev = last_sig_token(source, scan)
                if prev in (":", "|", "&", "=>", ",", "("):
                    scan = scan_balanced(source, scan, "{", "}")
                else:
                    end_pos = scan_balanced(source, scan, "{", "}")
                    matched_body = True
                    break
            elif ch == ";":
                end_pos = scan + 1
                break
            elif source.startswith("=>", scan) and has_equals:
                after_arrow = skip_ws_and_comments(source, scan + 2)
                if after_arrow < n and source[after_arrow] == "{":
                    end_pos = scan_balanced(source, after_arrow, "{", "}")
                    nxt = skip_ws(source, end_pos)
                    if nxt < n and source[nxt] == ";":
                        end_pos = nxt + 1
                else:
                    end_pos = scan_statement_end(source, after_arrow)
                matched_body = True
                break
            elif ch == "=" and not source.startswith("=>", scan) and not source.startswith("==", scan):
                has_equals = True
                scan += 1
            else:
                scan += 1

        if matched_body:
            dotted = f"{class_name}.{member_name}"
            if query is None or dotted == query or (allow_unqualified and member_name == query):
                s_line = line_of(offsets, line_start_of(offsets, decl_start))
                e_line = line_of(offsets, max(decl_start, end_pos - 1))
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


def _scan_ts_js_symbols(
    source: str,
    rel_path: str,
    lang: str,
    query: str | None,
) -> list[SymbolMatch]:
    """Scan TS/JS declarations, returning matches for query (or all when query is None)."""
    offsets = compute_line_offsets(source)
    lines = source.splitlines()
    matches: list[SymbolMatch] = []
    allow_unqualified = query is None or "." not in query
    idx = 0
    n = len(source)

    while idx < n:
        idx = skip_ws_and_comments(source, idx)
        if idx >= n:
            break

        decl_start = idx
        while idx < n and source[idx] == "@":
            idx += 1
            _, idx = read_ident(source, idx)
            idx = skip_ws(source, idx)
            if idx < n and source[idx] == "(":
                idx = scan_balanced(source, idx, "(", ")")
            idx = skip_ws_and_comments(source, idx)

        if idx >= n:
            break

        ch = source[idx]
        if ch in ("'", '"'):
            idx = scan_string(source, idx)
            continue
        if ch == "`":
            idx = scan_template(source, idx)
            continue
        if ch == "{":
            idx = scan_balanced(source, idx, "{", "}")
            continue
        if ch == "(":
            idx = scan_balanced(source, idx, "(", ")")
            continue
        if ch == "[":
            idx = scan_balanced(source, idx, "[", "]")
            continue
        if ch == "/" and prev_token_allows_regex(source, idx):
            idx = scan_regex(source, idx)
            continue

        if not is_ident_start(ch):
            idx += 1
            continue

        kw, after_kw = read_ident(source, idx)
        if kw in ("export", "default", "declare", "abstract", "async"):
            cur = skip_ws_and_comments(source, after_kw)
            while True:
                nxt_kw, after_nxt = read_ident(source, cur)
                if nxt_kw in ("default", "declare", "abstract", "async"):
                    cur = skip_ws_and_comments(source, after_nxt)
                else:
                    kw, after_kw = nxt_kw, after_nxt
                    break

        if kw in ("interface", "enum", "class"):
            cur = skip_ws_and_comments(source, after_kw)
            name, after_name = read_ident(source, cur)
            scan = after_name
            while scan < n and source[scan] != "{":
                if source[scan] == "<":
                    scan = scan_angle_generics(source, scan)
                elif source[scan] in ("'", '"'):
                    scan = scan_string(source, scan)
                elif source[scan] == ";":
                    break
                else:
                    scan += 1
            if scan < n and source[scan] == "{":
                end_pos = scan_balanced(source, scan, "{", "}")
                if name and (query is None or name == query or (allow_unqualified and name == query)):
                    s_line = line_of(offsets, line_start_of(offsets, decl_start))
                    e_line = line_of(offsets, max(decl_start, end_pos - 1))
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
                        _scan_ts_class_members(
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
            cur = skip_ws_and_comments(source, after_kw)
            name, after_name = read_ident(source, cur)
            end_pos = scan_statement_end(source, after_name)
            if name and (query is None or name == query):
                s_line = line_of(offsets, line_start_of(offsets, decl_start))
                e_line = line_of(offsets, max(decl_start, end_pos - 1))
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
            cur = skip_ws_and_comments(source, after_kw)
            if cur < n and source[cur] == "*":
                cur = skip_ws_and_comments(source, cur + 1)
            name, after_name = read_ident(source, cur)
            sig_end, has_body = scan_function_signature_end(source, after_name)
            end_pos = scan_balanced(source, sig_end, "{", "}") if has_body else sig_end
            if name and (query is None or name == query):
                s_line = line_of(offsets, line_start_of(offsets, decl_start))
                e_line = line_of(offsets, max(decl_start, end_pos - 1))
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
            cur = skip_ws_and_comments(source, after_kw)
            name, after_name = read_ident(source, cur)
            end_pos = scan_statement_end(source, after_name)
            if name and (query is None or name == query):
                s_line = line_of(offsets, line_start_of(offsets, decl_start))
                e_line = line_of(offsets, max(decl_start, end_pos - 1))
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


def slice_ts_js_symbols(
    source: str,
    rel_path: str,
    lang: str,
    query: str,
) -> list[SymbolMatch]:
    """Extract exact source slices for TS/JS classes, methods, interfaces, types, and functions."""
    return _scan_ts_js_symbols(source, rel_path, lang, query)


def extract_ts_js_symbol_locations(source: str, rel_path: str, lang: str) -> list[SymbolLocation]:
    """Extract verified line ranges for TS/JS declarations."""
    return [
        SymbolLocation(name=m.symbol, start_line=m.start_line, end_line=m.end_line)
        for m in _scan_ts_js_symbols(source, rel_path, lang, None)
    ]
