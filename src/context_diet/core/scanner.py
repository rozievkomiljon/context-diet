"""Repository scanner, .gitignore matcher, security boundary guards, and incremental cache."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from context_diet.core.parsers.python import extract_python_from_tree
from context_diet.core.parsers.rust import (
    extract_rust_raw_imports,
    extract_rust_skeleton_with_tags,
    extract_rust_symbol_locations,
)
from context_diet.core.parsers.typescript import (
    detect_nextjs_tags,
    extract_ts_js_raw_imports,
    extract_ts_js_skeleton,
    extract_ts_js_symbol_locations,
)
from context_diet.models import (
    IGNORED_DIRS,
    LANG_BY_EXT,
    LEGACY_LOCAL_CACHE_FILENAME,
    LOCAL_CACHE_FILENAME,
    MAX_FILE_BYTES,
    PARSER_VERSION,
    PYTHON_EXTENSIONS,
    RUST_EXTENSIONS,
    SENSITIVE_EXACT_NAMES,
    SENSITIVE_EXTENSIONS,
    SUPPORTED_EXTENSIONS,
    TS_JS_EXTENSIONS,
    ScannerWarning,
    SymbolLocation,
)

CACHE_IGNORE_NAMES: frozenset[str] = frozenset({
    LOCAL_CACHE_FILENAME,
    LEGACY_LOCAL_CACHE_FILENAME,
})


def is_sensitive_filename(filename: str) -> bool:
    """Return True if filename matches common secret, key, or credential files."""
    lower = filename.lower()
    if lower in SENSITIVE_EXACT_NAMES:
        return True
    if lower.startswith(".env.") or lower.startswith(("id_rsa", "id_ed25519", "id_dsa")):
        return True
    return Path(lower).suffix in SENSITIVE_EXTENSIONS


def is_within_root(path: Path, root_real: Path) -> bool:
    """Return True if path resolves safely inside root_real (prevents symlink traversal)."""
    try:
        resolved = path.resolve()
        resolved.relative_to(root_real)
        return True
    except (OSError, ValueError):
        return False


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


def iter_source_files(
    root: Path,
    allowed_extensions: frozenset[str] | None = None,
    *,
    respect_gitignore: bool = True,
    warnings: list[ScannerWarning] | None = None,
) -> Iterator[tuple[Path, str]]:
    """Yield (file_path, posix_rel_path) with .gitignore and security containment checks."""
    active_exts = (
        allowed_extensions if allowed_extensions is not None else SUPPORTED_EXTENSIONS
    )
    root_real = (root.parent if root.is_file() else root).resolve()

    if root.is_file():
        if is_sensitive_filename(root.name):
            if warnings is not None:
                warnings.append(
                    ScannerWarning(root.name, "sensitive_file", f"Skipped sensitive file: {root.name}")
                )
            return
        if not is_within_root(root, root_real):
            if warnings is not None:
                warnings.append(
                    ScannerWarning(root.name, "security_symlink", f"Skipped path outside root: {root.name}")
                )
            return
        if root.name not in CACHE_IGNORE_NAMES and root.suffix.lower() in active_exts:
            yield root, root.name
        return

    matcher = GitIgnoreMatcher() if respect_gitignore else None

    for dirpath_str, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        dirpath = Path(dirpath_str)
        rel_dir = "" if dirpath == root else dirpath.relative_to(root).as_posix()

        if matcher is not None:
            matcher.load_directory(dirpath, rel_dir)

        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in IGNORED_DIRS or d.startswith("."):
                continue
            sub_dir = dirpath / d
            rel_sub = f"{rel_dir}/{d}" if rel_dir else d
            if sub_dir.is_symlink() and not is_within_root(sub_dir, root_real):
                if warnings is not None:
                    warnings.append(
                        ScannerWarning(rel_sub, "security_symlink", f"Skipped symlink directory outside root: {rel_sub}")
                    )
                continue
            if matcher is not None and matcher.should_prune_dir(rel_sub):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if fname in CACHE_IGNORE_NAMES:
                continue
            rel_file = f"{rel_dir}/{fname}" if rel_dir else fname
            if is_sensitive_filename(fname):
                if warnings is not None:
                    warnings.append(
                        ScannerWarning(rel_file, "sensitive_file", f"Skipped sensitive file: {rel_file}")
                    )
                continue
            fpath = dirpath / fname
            if fpath.is_symlink() and not is_within_root(fpath, root_real):
                if warnings is not None:
                    warnings.append(
                        ScannerWarning(rel_file, "security_symlink", f"Skipped symlink file outside root: {rel_file}")
                    )
                continue
            if fpath.suffix.lower() not in active_exts:
                continue
            if matcher is not None and matcher.is_ignored(rel_file, is_dir=False):
                continue
            yield fpath, rel_file


def resolve_cache_path(target: Path, *, local_cache: bool) -> Path:
    """Return the JSON cache path in OS temp dir (default) or target root (--local-cache)."""
    if local_cache:
        base_dir = target.parent if target.is_file() else target
        return base_dir / LOCAL_CACHE_FILENAME
    repo_key = hashlib.sha256(target.resolve().as_posix().encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / "context_diet_cache" / f"{repo_key}.json"


def load_cache(cache_path: Path) -> dict[str, dict[str, Any]]:
    """Load cache entries if cache exists and matches PARSER_VERSION.

    When using `--local-cache`, falls back read-only to `.hydrogen_cache.json`
    if `.context_diet_cache.json` does not yet exist, without modifying or
    deleting legacy cache files.
    """
    candidates = [cache_path]
    if cache_path.name == LOCAL_CACHE_FILENAME:
        candidates.append(cache_path.with_name(LEGACY_LOCAL_CACHE_FILENAME))

    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("version") == PARSER_VERSION:
            entries = data.get("entries")
            if isinstance(entries, dict):
                return entries
    return {}


def save_cache_atomic(cache_path: Path, entries: dict[str, dict[str, Any]]) -> None:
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


def hash_file_sha256(file_path: Path) -> str:
    """Stream file bytes in chunks and return SHA-256 hex digest."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        while chunk := fh.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def parse_source_bytes(
    raw_bytes: bytes,
    ext: str,
    rel_path: str,
    file_path: Path,
) -> tuple[str, int, str | None, list[str], list[str], list[SymbolLocation]]:
    """Decode UTF-8 source bytes and extract skeleton, tags, imports, and symbol ranges."""
    try:
        source = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return "", 0, f"<!-- Skipped ({type(exc).__name__}): {exc} -->", [], [], []

    if "\x00" in source:
        return "", len(source), "<!-- Skipped (BinaryFile): null bytes detected -->", [], [], []

    raw_chars = len(source)
    if ext in PYTHON_EXTENSIONS:
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            msg = exc.msg or "invalid syntax"
            loc = f"line {exc.lineno}" if exc.lineno else "unknown line"
            return "", raw_chars, f"<!-- SyntaxError: {msg} ({loc}) -->", [], [], []

        skeleton, tags, raw_imports, locations = extract_python_from_tree(tree)
        return skeleton, raw_chars, None, tags, raw_imports, locations

    if ext in TS_JS_EXTENSIONS:
        lang = LANG_BY_EXT.get(ext, "ts")
        skeleton = extract_ts_js_skeleton(source)
        tags = detect_nextjs_tags(rel_path or file_path.name, file_path)
        raw_imports = extract_ts_js_raw_imports(source)
        locations = extract_ts_js_symbol_locations(source, rel_path, lang)
        return skeleton, raw_chars, None, tags, raw_imports, locations

    if ext in RUST_EXTENSIONS:
        skeleton, tags = extract_rust_skeleton_with_tags(source)
        raw_imports = extract_rust_raw_imports(source)
        locations = extract_rust_symbol_locations(source, rel_path)
        return skeleton, raw_chars, None, tags, raw_imports, locations

    return "", raw_chars, None, [], [], []


def _deserialize_locations(raw_locs: Any) -> list[SymbolLocation]:
    if not isinstance(raw_locs, list):
        return []
    out: list[SymbolLocation] = []
    for item in raw_locs:
        if isinstance(item, dict) and "name" in item and "start_line" in item and "end_line" in item:
            out.append(
                SymbolLocation(
                    name=str(item["name"]),
                    start_line=int(item["start_line"]),
                    end_line=int(item["end_line"]),
                )
            )
    return out


def extract_file_with_cache(
    file_path: Path,
    rel_path: str,
    cache_entries: dict[str, dict[str, Any]],
    *,
    use_cache: bool,
    max_file_bytes: int = MAX_FILE_BYTES,
    warnings: list[ScannerWarning] | None = None,
) -> tuple[str, int, str | None, list[str], list[str], list[SymbolLocation], bool, bool]:
    """Extract skeleton, imports, and line ranges using incremental cache and size/binary guards.

    Returns (skeleton, raw_chars, error_comment, tags, raw_imports, locations, cache_hit, cache_dirty).
    """
    ext = file_path.suffix.lower()
    try:
        st = file_path.stat()
        mtime_ns = st.st_mtime_ns
        raw_size = st.st_size
    except OSError as exc:
        return "", 0, f"<!-- Skipped ({type(exc).__name__}): {exc} -->", [], [], [], False, False

    if raw_size > max_file_bytes:
        msg = f"Skipped oversized file ({raw_size} bytes > {max_file_bytes} limit)"
        if warnings is not None:
            warnings.append(ScannerWarning(rel_path, "oversized_file", msg))
        return "", 0, f"<!-- {msg} -->", [], [], [], False, False

    if not use_cache:
        try:
            raw_bytes = file_path.read_bytes()
        except OSError as exc:
            return "", 0, f"<!-- Skipped ({type(exc).__name__}): {exc} -->", [], [], [], False, False
        skeleton, raw_chars, err_comment, tags, raw_imports, locs = parse_source_bytes(
            raw_bytes, ext, rel_path, file_path
        )
        if err_comment and warnings is not None:
            warnings.append(ScannerWarning(rel_path, "parser_warning", err_comment))
        return skeleton, raw_chars, err_comment, tags, raw_imports, locs, False, False

    cached = cache_entries.get(rel_path)
    if isinstance(cached, dict) and cached.get("raw_size") == raw_size:
        cached_lines = cached.get("skeleton_lines")
        cached_tags = cached.get("tags")
        cached_imports = cached.get("raw_imports")
        cached_locs = cached.get("symbol_locations")
        if (
            isinstance(cached_lines, list)
            and isinstance(cached_tags, list)
            and isinstance(cached_imports, list)
            and isinstance(cached_locs, list)
        ):
            if cached.get("mtime_ns") == mtime_ns:
                skeleton = "\n".join(str(x) for x in cached_lines)
                raw_chars = int(cached.get("raw_chars", raw_size))
                err_comment = cached.get("error_comment")
                if err_comment and warnings is not None:
                    warnings.append(ScannerWarning(rel_path, "parser_warning", str(err_comment)))
                return (
                    skeleton,
                    raw_chars,
                    err_comment,
                    [str(t) for t in cached_tags],
                    [str(i) for i in cached_imports],
                    _deserialize_locations(cached_locs),
                    True,
                    False,
                )

            try:
                file_hash = hash_file_sha256(file_path)
            except OSError:
                file_hash = ""
            if file_hash and file_hash == cached.get("sha256"):
                cached["mtime_ns"] = mtime_ns
                skeleton = "\n".join(str(x) for x in cached_lines)
                raw_chars = int(cached.get("raw_chars", raw_size))
                err_comment = cached.get("error_comment")
                if err_comment and warnings is not None:
                    warnings.append(ScannerWarning(rel_path, "parser_warning", str(err_comment)))
                return (
                    skeleton,
                    raw_chars,
                    err_comment,
                    [str(t) for t in cached_tags],
                    [str(i) for i in cached_imports],
                    _deserialize_locations(cached_locs),
                    True,
                    True,
                )

    try:
        raw_bytes = file_path.read_bytes()
    except OSError as exc:
        return "", 0, f"<!-- Skipped ({type(exc).__name__}): {exc} -->", [], [], [], False, False

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    skeleton, raw_chars, err_comment, tags, raw_imports, locs = parse_source_bytes(
        raw_bytes, ext, rel_path, file_path
    )
    if err_comment and warnings is not None:
        warnings.append(ScannerWarning(rel_path, "parser_warning", err_comment))

    cache_entries[rel_path] = {
        "skeleton_lines": skeleton.split("\n") if skeleton else [],
        "tags": tags,
        "raw_imports": raw_imports,
        "symbol_locations": [
            {"name": loc.name, "start_line": loc.start_line, "end_line": loc.end_line}
            for loc in locs
        ],
        "raw_size": raw_size,
        "raw_chars": raw_chars,
        "mtime_ns": mtime_ns,
        "sha256": sha256,
        "error_comment": err_comment,
    }
    return skeleton, raw_chars, err_comment, tags, raw_imports, locs, False, True
