"""Rust (.rs) lexical skeleton extractor, Tauri detector, import extractor, and symbol slicer."""

from __future__ import annotations

import re

from context_diet.core.parsers.python import add_tag
from context_diet.core.parsers.typescript import (
    compute_line_offsets,
    is_ident_start,
    line_of,
    line_start_of,
    read_ident,
    scan_angle_generics,
    scan_string,
    skip_ws,
    strip_c_comments,
)
from context_diet.models import SymbolLocation, SymbolMatch

_TAURI_CMD_RE = re.compile(r"#\[\s*tauri\s*::\s*command\s*\]")
_RS_MOD_RE = re.compile(r"(?:^|\s)(?:pub(?:\([^)]*\))?\s+)?mod\s+([A-Za-z_][A-Za-z0-9_]*)\s*;")
_RS_USE_CRATE_RE = re.compile(r"(?:^|\s)(?:pub(?:\([^)]*\))?\s+)?use\s+crate::([^;]+);")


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
    """Scan a Rust raw string (r"...", r#"..."#, br#"..."#) if present at idx."""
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
            idx = scan_string(src, idx)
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
            idx = scan_string(src, idx)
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


def _consume_rs_visibility_and_mods(src: str, idx: int) -> tuple[bool, str, int]:
    """Consume optional Rust visibility and fn/item modifiers starting at idx."""
    n = len(src)
    is_pub = False

    while idx < n:
        idx = _skip_rs_ws_and_comments(src, idx)
        if idx >= n or not is_ident_start(src[idx]):
            return is_pub, "", idx
        kw, after_kw = read_ident(src, idx)

        if kw == "pub":
            is_pub = True
            nxt = _skip_rs_ws_and_comments(src, after_kw)
            if nxt < n and src[nxt] == "(":
                after_kw = _scan_rs_balanced(src, nxt, "(", ")")
            idx = after_kw
            continue

        if kw in ("unsafe", "async", "const"):
            nxt = _skip_rs_ws_and_comments(src, after_kw)
            nxt_kw, _ = read_ident(src, nxt)
            if kw == "const" and nxt_kw not in ("fn", "unsafe", "extern"):
                return is_pub, kw, after_kw
            idx = after_kw
            continue

        if kw == "extern":
            nxt = _skip_rs_ws_and_comments(src, after_kw)
            if nxt < n and src[nxt] == '"':
                after_kw = scan_string(src, nxt)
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
                add_tag(tags, "[Tauri Commands]")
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
                    add_tag(tags, "[Tauri Commands]")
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

        end_pos, delim = _scan_rs_to_semicolon_or_brace(source, max(idx + 1, after_kw))
        idx = _scan_rs_balanced(source, end_pos, "{", "}") if delim == "{" else end_pos
        pending_attrs = []

    return "\n\n".join(blocks), tags


def extract_rust_skeleton(source: str) -> str:
    """Extract structural skeleton for a Rust (.rs) source file."""
    skeleton, _ = extract_rust_skeleton_with_tags(source)
    return skeleton


def extract_rust_raw_imports(source: str) -> list[str]:
    """Extract raw Rust `mod` and `use crate::...` descriptors."""
    clean = strip_c_comments(source)
    items: list[str] = []
    for m in _RS_MOD_RE.finditer(clean):
        items.append(f"rs:mod:{m.group(1)}")
    for m in _RS_USE_CRATE_RE.finditer(clean):
        items.append(f"rs:use:{' '.join(m.group(1).split())}")
    return items


def _extract_rs_impl_type_name(header: str) -> str:
    """Extract the target type name from a Rust `impl` header."""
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
        elif angle == 0 and paren == 0 and is_ident_start(ch):
            word, end_i = read_ident(clean, i)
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
        pos = target_slice.find("impl")
        if pos != -1:
            pos = skip_ws(target_slice, pos + 4)
            if pos < len(target_slice) and target_slice[pos] == "<":
                pos = scan_angle_generics(target_slice, pos)
            target_slice = target_slice[pos:]

    before_generic = target_slice.split("<", 1)[0].strip()
    ident_match = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", before_generic)
    return ident_match[-1] if ident_match else ""


def _scan_rust_symbols(
    source: str,
    rel_path: str,
    query: str | None,
) -> list[SymbolMatch]:
    """Scan Rust structs, enums, traits, impl methods, and fns."""
    offsets = compute_line_offsets(source)
    lines = source.splitlines()
    matches: list[SymbolMatch] = []
    allow_unqualified = query is None or "." not in query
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
            name, after_name = read_ident(source, cur)
            end_pos, delim = _scan_rs_to_semicolon_or_brace(source, after_name)
            item_end = _scan_rs_balanced(source, end_pos, "{", "}") if delim == "{" else end_pos
            if name and (query is None or name == query):
                s_line = line_of(offsets, line_start_of(offsets, decl_start))
                e_line = line_of(offsets, max(decl_start, item_end - 1))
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
                        m_name, m_after_name = read_ident(source, m_cur)
                        m_end_pos, m_delim = _scan_rs_to_semicolon_or_brace(source, m_after_name)
                        m_full_end = (
                            _scan_rs_balanced(source, m_end_pos, "{", "}")
                            if m_delim == "{"
                            else m_end_pos
                        )
                        if m_name and type_name:
                            dotted = f"{type_name}.{m_name}"
                            if query is None or dotted == query or (allow_unqualified and m_name == query):
                                s_line = line_of(offsets, line_start_of(offsets, m_start))
                                e_line = line_of(offsets, max(m_start, m_full_end - 1))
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


def slice_rust_symbols(source: str, rel_path: str, query: str) -> list[SymbolMatch]:
    """Extract exact source slices for Rust structs, enums, traits, impl methods, and fns."""
    return _scan_rust_symbols(source, rel_path, query)


def extract_rust_symbol_locations(source: str, rel_path: str) -> list[SymbolLocation]:
    """Extract verified line ranges for Rust declarations."""
    return [
        SymbolLocation(name=m.symbol, start_line=m.start_line, end_line=m.end_line)
        for m in _scan_rust_symbols(source, rel_path, None)
    ]
