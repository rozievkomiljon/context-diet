"""Shared data models and constants for Context Diet."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

VERSION = "2.0.0"
PARSER_VERSION = "5"
MANIFEST_VERSION = "2.0"
TOKEN_ESTIMATION_METHOD = "chars_div_4"
TOKEN_ESTIMATION_NOTE = (
    "Estimated via len(text) // 4 heuristic; not an exact model tokenizer count."
)

DEFAULT_MAX_FILES = 150
DEFAULT_MAX_TOKENS = 12000
MAX_FILE_BYTES = 1_048_576
MAX_PREVIEW_LEN = 70
LOCAL_CACHE_FILENAME = ".context_diet_cache.json"
LEGACY_LOCAL_CACHE_FILENAME = ".hydrogen_cache.json"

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

SENSITIVE_EXACT_NAMES: frozenset[str] = frozenset({
    ".env",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    "serviceaccountkey.json",
    "id_rsa",
    "id_ed25519",
    "id_dsa",
})

SENSITIVE_EXTENSIONS: frozenset[str] = frozenset({
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".crt",
    ".der",
})

PYTHON_EXTENSIONS: frozenset[str] = frozenset({".py"})
TS_JS_EXTENSIONS: frozenset[str] = frozenset({".ts", ".tsx", ".js", ".jsx"})
RUST_EXTENSIONS: frozenset[str] = frozenset({".rs"})
SUPPORTED_EXTENSIONS: frozenset[str] = (
    PYTHON_EXTENSIONS | TS_JS_EXTENSIONS | RUST_EXTENSIONS
)

VALID_FORMATS: frozenset[str] = frozenset({"markdown", "json", "tree"})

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


@dataclass(frozen=True)
class RankSignal:
    """Single explainable scoring signal contributing to file priority."""

    name: str
    delta: int
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SymbolLocation:
    """Verified symbol name and 1-based line range inside a source file."""

    name: str
    start_line: int
    end_line: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "line_range": f"L{self.start_line}-L{self.end_line}",
        }


@dataclass(frozen=True)
class SymbolMatch:
    """Matched symbol source slice with 1-based line numbers."""

    rel_path: str
    lang: str
    symbol: str
    start_line: int
    end_line: int
    code: str


@dataclass(frozen=True)
class ScannerWarning:
    """Explicit warning emitted during repository scanning or parsing."""

    path: str
    category: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CandidateRecord:
    """Compact extracted skeleton record held for ranking and budget emission."""

    score: int
    rel_path: str
    lang: str
    tags: tuple[str, ...]
    skeleton: str
    error_comment: str | None
    block_text: str
    raw_chars: int
    signals: tuple[RankSignal, ...] = ()
    symbol_locations: tuple[SymbolLocation, ...] = ()
    depends_on: tuple[str, ...] = ()
    imported_by: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class SelectedItem:
    """Manifest entry describing a selected file and why it was included."""

    path: str
    language: str
    score: int
    estimated_tokens: int
    tags: list[str]
    signals: list[dict[str, Any]]
    selection_reason: str
    line_ranges: list[dict[str, Any]] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    imported_by: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class OmittedItem:
    """Manifest entry describing an omitted file and why it was excluded."""

    path: str
    score: int | None
    estimated_tokens: int
    omission_reason: str
    signals: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Manifest:
    """Versioned machine-readable manifest explaining context selection."""

    schema_version: str
    root: str
    task: str | None
    token_estimation_method: str
    token_estimation_note: str
    max_tokens: int
    max_files: int
    estimated_raw_tokens: int
    estimated_diet_tokens: int
    files_selected_count: int
    files_omitted_count: int
    cache_hits: int
    cache_misses: int
    selected: list[SelectedItem]
    omitted: list[OmittedItem]
    warnings: list[ScannerWarning]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "root": self.root,
            "task": self.task,
            "budget": {
                "max_tokens": self.max_tokens,
                "max_files": self.max_files,
                "estimated_raw_tokens": self.estimated_raw_tokens,
                "estimated_diet_tokens": self.estimated_diet_tokens,
                "token_estimation_method": self.token_estimation_method,
                "token_estimation_note": self.token_estimation_note,
            },
            "cache": {
                "hits": self.cache_hits,
                "misses": self.cache_misses,
            },
            "counts": {
                "selected": self.files_selected_count,
                "omitted": self.files_omitted_count,
                "warnings": len(self.warnings),
            },
            "selected": [item.to_dict() for item in self.selected],
            "omitted": [item.to_dict() for item in self.omitted],
            "warnings": [w.to_dict() for w in self.warnings],
        }


@dataclass(frozen=True)
class ContextPack:
    """Complete task-aware context pack returned by `build_context_pack`."""

    root: str
    task: str | None
    output_format: str
    rendered_output: str
    manifest: Manifest
    selected_records: list[CandidateRecord]
    changed_files: list[str]
    warnings: list[ScannerWarning]
