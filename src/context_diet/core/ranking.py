"""Deterministic, explainable architectural and task-aware ranking."""

from __future__ import annotations

import re
from pathlib import Path

from context_diet.models import CandidateRecord, RankSignal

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

_TASK_STOPWORDS: frozenset[str] = frozenset({
    "the",
    "and",
    "for",
    "with",
    "add",
    "fix",
    "update",
    "create",
    "remove",
    "delete",
    "implement",
    "make",
    "to",
    "in",
    "of",
    "on",
    "from",
    "a",
    "an",
    "is",
    "are",
    "by",
    "this",
    "that",
    "into",
    "onto",
    "application",
    "app",
    "project",
    "code",
    "bug",
    "issue",
    "feature",
    "support",
    "use",
    "using",
    "need",
    "should",
    "please",
})

_TERM_ALIASES: dict[str, tuple[str, ...]] = {
    "authentication": ("auth", "login"),
    "authorization": ("auth", "permission"),
    "passwords": ("password",),
    "users": ("user",),
    "accounts": ("account",),
    "models": ("model",),
    "routes": ("route", "url"),
    "endpoints": ("endpoint", "route"),
    "serializers": ("serializer",),
    "database": ("db", "model"),
    "nextjs": ("next",),
    "typescript": ("ts",),
    "javascript": ("js",),
}


def parse_focus_keywords(raw_focus: str | None) -> tuple[str, ...]:
    """Parse --focus comma-separated keywords into lowercase tokens."""
    if not raw_focus:
        return ()
    return tuple(tok.strip().lower() for tok in raw_focus.split(",") if tok.strip())


def tokenize_task(task: str | None) -> tuple[str, ...]:
    """Split a natural-language task prompt into deterministic domain search terms."""
    if not task or not task.strip():
        return ()
    raw_words = re.findall(r"[A-Za-z0-9]+", task)
    terms: list[str] = []
    seen: set[str] = set()

    def add_term(tok: str) -> None:
        low = tok.lower()
        if len(low) < 2 or low in _TASK_STOPWORDS:
            return
        if low not in seen:
            seen.add(low)
            terms.append(low)
        for alias in _TERM_ALIASES.get(low, ()):
            if alias not in seen:
                seen.add(alias)
                terms.append(alias)

    for word in raw_words:
        # Split camelCase segments as well as whole word
        parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|\d|\b)|[0-9]+", word)
        if len(parts) > 1:
            for part in parts:
                add_term(part)
        add_term(word)

    return tuple(terms)


def is_test_or_script_path(rel_path: str) -> bool:
    """Return True if rel_path belongs to tests, fixtures, seeds, or scripts."""
    lower_path = rel_path.replace("\\", "/").lower()
    parts = [p for p in lower_path.split("/") if p]
    filename = parts[-1] if parts else ""
    stem = Path(filename).stem.lower()
    dir_parts = set(parts[:-1])
    return (
        bool(dir_parts & _TIER3_DIRS)
        or filename.startswith("test_")
        or filename.endswith(_TIER3_TEST_SUFFIXES)
        or stem in ("conftest", "seed", "seeds", "fixture", "fixtures")
    )


def score_file_explained(
    rel_path: str,
    tags: list[str] | tuple[str, ...] = (),
    skeleton: str = "",
    focus_keywords: tuple[str, ...] = (),
    extra_boost: int = 0,
    task_terms: tuple[str, ...] = (),
) -> tuple[int, tuple[RankSignal, ...]]:
    """Compute a deterministic score and explicit RankSignal breakdown for a file."""
    norm_path = rel_path.replace("\\", "/")
    lower_path = norm_path.lower()
    parts = [p for p in lower_path.split("/") if p]
    filename = parts[-1] if parts else ""
    stem = Path(filename).stem.lower()
    dir_parts = set(parts[:-1])

    signals: list[RankSignal] = []

    is_tier3 = is_test_or_script_path(norm_path)
    if is_tier3:
        is_explicit_test = "test" in filename or bool(
            dir_parts & {"tests", "test", "__tests__", "spec", "specs"}
        )
        tier_score = 80 if is_explicit_test else 100
        tier_detail = "Test file" if is_explicit_test else "Helper script, seed, or fixture"
        signals.append(RankSignal("tier_3_test_or_script", tier_score, tier_detail))
    else:
        tier1_tags = [
            t for t in tags if t in _HIGH_PRIORITY_TAGS or t.startswith("[Next.js API Route:")
        ]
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
        if tier1_tags or has_tier1_name:
            reason = (
                f"Framework tag {', '.join(tier1_tags)}"
                if tier1_tags
                else f"Tier 1 structural filename `{filename}`"
            )
            signals.append(RankSignal("tier_1_architecture", 300, reason))
        else:
            has_tier2_hint = (
                bool(dir_parts & _TIER2_DIRS_OR_STEMS)
                or stem in _TIER2_DIRS_OR_STEMS
                or any(tag.startswith("[Next.js ") for tag in tags)
            )
            tier_score = 220 if has_tier2_hint else 200
            tier_detail = (
                "Service, view, controller, middleware, or UI page/layout"
                if has_tier2_hint
                else "Standard source module"
            )
            signals.append(RankSignal("tier_2_module", tier_score, tier_detail))

    if focus_keywords:
        haystack_parts = [lower_path]
        if tags:
            haystack_parts.append(" ".join(tags).lower())
        if skeleton:
            haystack_parts.append(skeleton.lower())
        haystack = "\n".join(haystack_parts)
        matched_focus = [kw for kw in focus_keywords if kw in haystack]
        if matched_focus:
            signals.append(
                RankSignal(
                    "focus_match",
                    1000,
                    f"Matched --focus keyword(s): {', '.join(matched_focus)}",
                )
            )

    if task_terms:
        path_tokens = set(re.findall(r"[a-z0-9]+", lower_path))
        path_hits = [
            t for t in task_terms if t in path_tokens or (len(t) >= 4 and t in lower_path)
        ]
        if path_hits:
            delta = 250 * min(len(path_hits), 3)
            signals.append(
                RankSignal(
                    "task_path_match",
                    delta,
                    f"Task term(s) matched path: {', '.join(path_hits[:5])}",
                )
            )

        if skeleton:
            lower_skel = skeleton.lower()
            skel_hits = [t for t in task_terms if t in lower_skel]
            if skel_hits:
                delta = 180 * min(len(skel_hits), 4)
                signals.append(
                    RankSignal(
                        "task_symbol_match",
                        delta,
                        f"Task term(s) matched extracted symbols: {', '.join(skel_hits[:5])}",
                    )
                )

        lower_tags = " ".join(tags).lower()
        fw_matched: list[str] = []
        if "django" in task_terms and ("django" in lower_tags or "drf" in lower_tags):
            fw_matched.append("django")
        if "fastapi" in task_terms and "fastapi" in lower_tags:
            fw_matched.append("fastapi")
        if ("next" in task_terms or "nextjs" in task_terms) and "next.js" in lower_tags:
            fw_matched.append("nextjs")
        if ("tauri" in task_terms or "rust" in task_terms) and (
            "tauri" in lower_tags or lower_path.endswith(".rs")
        ):
            fw_matched.append("rust/tauri")
        if fw_matched:
            signals.append(
                RankSignal(
                    "task_framework_match",
                    250,
                    f"Task matched framework/runtime: {', '.join(fw_matched)}",
                )
            )

    if extra_boost >= 2000:
        signals.append(RankSignal("git_changed", extra_boost, "Modified or untracked in Git"))
    elif extra_boost > 0:
        signals.append(
            RankSignal(
                "git_changed_dependent",
                extra_boost,
                "Direct reverse dependent of a Git-changed file",
            )
        )

    total = sum(sig.delta for sig in signals)
    return total, tuple(signals)


def score_file(
    rel_path: str,
    tags: list[str] | tuple[str, ...] = (),
    skeleton: str = "",
    focus_keywords: tuple[str, ...] = (),
    extra_boost: int = 0,
) -> int:
    """Compute a deterministic architectural importance score for a file."""
    total, _ = score_file_explained(
        rel_path,
        tags,
        skeleton,
        focus_keywords,
        extra_boost=extra_boost,
    )
    return total


def expand_task_relationships(
    records: list[CandidateRecord],
    depends_on: dict[str, list[str]],
    direct_reverse: dict[str, list[str]],
    task_terms: tuple[str, ...],
) -> None:
    """Boost dependency neighbors and related tests of top task-relevant anchors in-place."""
    if not task_terms:
        return

    anchor_paths: list[str] = []
    for rec in records:
        if any(
            s.name in ("task_path_match", "task_symbol_match", "git_changed")
            for s in rec.signals
        ):
            anchor_paths.append(rec.rel_path)

    if not anchor_paths:
        return

    anchor_set = set(anchor_paths)
    anchor_stems = {
        Path(p).stem.lower()
        for p in anchor_paths
        if Path(p).stem.lower() not in ("__init__", "index", "mod", "lib", "main")
    }

    neighbor_to_anchor: dict[str, str] = {}
    for anchor in sorted(anchor_paths):
        for dep in depends_on.get(anchor, ()):
            if dep not in anchor_set and dep not in neighbor_to_anchor:
                neighbor_to_anchor[dep] = anchor
        for rev in direct_reverse.get(anchor, ()):
            if rev not in anchor_set and rev not in neighbor_to_anchor:
                neighbor_to_anchor[rev] = anchor

    for rec in records:
        new_signals = list(rec.signals)
        added = 0
        if rec.rel_path in neighbor_to_anchor and not is_test_or_script_path(rec.rel_path):
            anchor = neighbor_to_anchor[rec.rel_path]
            sig = RankSignal(
                "task_dependency_neighbor",
                350,
                f"Connected via import graph to task-relevant `{anchor}`",
            )
            new_signals.append(sig)
            added += sig.delta

        if is_test_or_script_path(rec.rel_path):
            test_deps = set(depends_on.get(rec.rel_path, ()))
            direct_hit = sorted(test_deps & anchor_set)
            stem = Path(rec.rel_path).stem.lower()
            stem_hit = [a_stem for a_stem in sorted(anchor_stems) if a_stem in stem]
            if direct_hit:
                sig = RankSignal(
                    "related_test",
                    240,
                    f"Test directly imports task-relevant `{direct_hit[0]}`",
                )
                new_signals.append(sig)
                added += sig.delta
            elif stem_hit:
                sig = RankSignal(
                    "related_test",
                    180,
                    f"Test filename matches task module stem `{stem_hit[0]}`",
                )
                new_signals.append(sig)
                added += sig.delta

        if added > 0:
            rec.signals = tuple(new_signals)
            rec.score += added
