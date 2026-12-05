"""Context Pack builder, formatter, and backward-compatible run_extraction API."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, TextIO

from context_diet.core.budget import estimate_tokens, format_omitted_footer, subdir_bucket
from context_diet.core.dependencies import (
    build_dependency_graph,
    compute_blast_radius,
    detect_git_changed_files,
)
from context_diet.core.manifest import build_manifest
from context_diet.core.parsers.python import add_tag
from context_diet.core.ranking import (
    expand_task_relationships,
    score_file_explained,
    tokenize_task,
)
from context_diet.core.scanner import (
    extract_file_with_cache,
    iter_source_files,
    load_cache,
    resolve_cache_path,
    save_cache_atomic,
)
from context_diet.models import (
    DEFAULT_MAX_FILES,
    DEFAULT_MAX_TOKENS,
    LANG_BY_EXT,
    TOKEN_ESTIMATION_METHOD,
    TOKEN_ESTIMATION_NOTE,
    VALID_FORMATS,
    CandidateRecord,
    ContextPack,
    OmittedItem,
    RankSignal,
    ScannerWarning,
    SelectedItem,
    SymbolLocation,
)


def summarize_tree_symbols(skeleton: str, lang: str) -> list[str]:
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
            elif (
                not raw_line.startswith(" ")
                and "=" in line
                and not line.startswith(("@", '"', "'"))
            ):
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


def render_record_text(
    rel_path: str,
    lang: str,
    tags: list[str] | tuple[str, ...],
    skeleton: str,
    error_comment: str | None,
    *,
    output_format: str,
    signals: tuple[RankSignal, ...] = (),
    include_task_notes: bool = False,
) -> str:
    """Render a single file record for markdown or tree output."""
    tag_suffix = (" " + " ".join(tags)) if tags else ""

    if output_format == "tree":
        if error_comment is not None:
            return f"`{rel_path}`{tag_suffix} -> {error_comment}\n"
        if skeleton.strip():
            symbols = summarize_tree_symbols(skeleton, lang)
            summary = ", ".join(symbols) if symbols else skeleton.splitlines()[0].strip()
            return f"`{rel_path}`{tag_suffix} -> {summary}\n"
        if tags:
            return f"`{rel_path}`{tag_suffix}\n"
        return ""

    reason_line = ""
    if include_task_notes and signals:
        highlights = ", ".join(f"{s.name} ({s.delta:+d})" for s in signals)
        reason_line = f"> Signals: {highlights}\n"

    if error_comment is not None:
        return f"\n## `{rel_path}`{tag_suffix}\n{reason_line}{error_comment}\n"
    if skeleton.strip():
        return f"\n## `{rel_path}`{tag_suffix}\n{reason_line}```{lang}\n{skeleton}\n```\n"
    if tags:
        return f"\n## `{rel_path}`{tag_suffix}\n{reason_line}"
    return ""


def _build_json_payload(
    *,
    display_root: str,
    task: str | None,
    records: list[CandidateRecord],
    max_file_omitted: list[tuple[int, str, Path]],
    max_tokens: int,
    max_files: int,
    cache_hits: int,
    cache_misses: int,
    warnings: list[ScannerWarning],
    include_manifest: bool,
) -> tuple[str, int, int, int, list[CandidateRecord], Any]:
    """Serialize ranked records into valid JSON respecting --max-tokens."""
    included_files: list[dict[str, Any]] = []
    selected_records: list[CandidateRecord] = []
    selected_items: list[SelectedItem] = []
    omitted_items: list[OmittedItem] = []
    omitted_count = 0
    omitted_tokens = 0
    omitted_dirs: Counter[str] = Counter()
    raw_chars = 0
    emitted_files = 0
    non_empty_emitted = 0

    running_chars = 360
    budget_exhausted = False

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
        if include_manifest or task is not None:
            file_obj["signals"] = [s.to_dict() for s in rec.signals]
            file_obj["line_ranges"] = [loc.to_dict() for loc in rec.symbol_locations]
            file_obj["depends_on"] = list(rec.depends_on)
            file_obj["imported_by"] = list(rec.imported_by)

        entry_len = len(json.dumps(file_obj, ensure_ascii=False)) + 8
        projected_tokens = (running_chars + entry_len) // 4
        item_tokens = estimate_tokens(content)

        if not budget_exhausted and (non_empty_emitted == 0 or projected_tokens <= max_tokens):
            included_files.append(file_obj)
            selected_records.append(rec)
            running_chars += entry_len
            emitted_files += 1
            non_empty_emitted += 1
            raw_chars += rec.raw_chars
            selected_items.append(
                SelectedItem(
                    path=rec.rel_path,
                    language=rec.lang,
                    score=rec.score,
                    estimated_tokens=item_tokens,
                    tags=list(rec.tags),
                    signals=[s.to_dict() for s in rec.signals],
                    selection_reason=(
                        "Forced top-1 selection within minimum output guarantee"
                        if non_empty_emitted == 1 and projected_tokens > max_tokens
                        else "Ranked within token budget"
                    ),
                    line_ranges=[loc.to_dict() for loc in rec.symbol_locations],
                    depends_on=list(rec.depends_on),
                    imported_by=list(rec.imported_by),
                )
            )
        else:
            budget_exhausted = True
            omitted_count += 1
            omitted_tokens += entry_len // 4
            omitted_dirs[subdir_bucket(rec.rel_path)] += 1
            omitted_items.append(
                OmittedItem(
                    path=rec.rel_path,
                    score=rec.score,
                    estimated_tokens=item_tokens,
                    omission_reason="exceeds_token_budget",
                    signals=[s.to_dict() for s in rec.signals],
                )
            )

    for pre_score, rel_path, fpath in max_file_omitted:
        omitted_count += 1
        omitted_dirs[subdir_bucket(rel_path)] += 1
        est_tok = 0
        try:
            est_tok = fpath.stat().st_size // 4
            omitted_tokens += est_tok
        except OSError:
            pass
        omitted_items.append(
            OmittedItem(
                path=rel_path,
                score=pre_score,
                estimated_tokens=est_tok,
                omission_reason="exceeds_max_files",
            )
        )

    top_dirs = [
        {"directory": d, "files_count": cnt}
        for d, cnt in sorted(omitted_dirs.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    ]

    raw_tokens = raw_chars // 4
    manifest = build_manifest(
        root=display_root,
        task=task,
        max_tokens=max_tokens,
        max_files=max_files,
        estimated_raw_tokens=raw_tokens,
        estimated_diet_tokens=0,
        cache_hits=cache_hits,
        cache_misses=cache_misses,
        selected=selected_items,
        omitted=omitted_items,
        warnings=warnings,
    )

    payload: dict[str, Any] = {
        "meta": {
            "root": display_root,
            "format": "json",
            "task": task,
            "token_estimation_method": TOKEN_ESTIMATION_METHOD,
            "token_estimation_note": TOKEN_ESTIMATION_NOTE,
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
    if include_manifest or task is not None:
        payload["manifest"] = manifest.to_dict()

    rendered = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    diet_tokens = estimate_tokens(rendered)
    saved_pct = round(
        ((raw_tokens - diet_tokens) / raw_tokens) * 100.0 if raw_tokens > 0 else 0.0,
        1,
    )
    payload["meta"]["diet_tokens"] = diet_tokens
    payload["meta"]["saved_pct"] = saved_pct

    manifest = build_manifest(
        root=display_root,
        task=task,
        max_tokens=max_tokens,
        max_files=max_files,
        estimated_raw_tokens=raw_tokens,
        estimated_diet_tokens=diet_tokens,
        cache_hits=cache_hits,
        cache_misses=cache_misses,
        selected=selected_items,
        omitted=omitted_items,
        warnings=warnings,
    )
    if include_manifest or task is not None:
        payload["manifest"] = manifest.to_dict()

    final_json = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    return final_json, emitted_files, raw_chars, len(final_json), selected_records, manifest


def build_context_pack(
    target: Path,
    *,
    task: str | None = None,
    max_files: int = DEFAULT_MAX_FILES,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    focus_keywords: tuple[str, ...] = (),
    respect_gitignore: bool = True,
    output_format: str = "markdown",
    use_cache: bool = True,
    local_cache: bool = False,
    changed_only_boost: bool = False,
    include_manifest: bool = False,
    allowed_extensions: frozenset[str] | None = None,
    err: TextIO | None = None,
) -> tuple[ContextPack, int, int, int, int, int]:
    """Build a ContextPack with explainable scoring, dependency context, and manifest.

    Returns (pack, emitted_files, raw_chars, diet_chars, cache_hits, cache_misses).
    """
    stderr = err if err is not None else sys.stderr
    display_root = target.as_posix() if target.as_posix() != "." else "."
    task_terms = tokenize_task(task)
    warnings: list[ScannerWarning] = []

    cache_path = resolve_cache_path(target, local_cache=local_cache)
    cache_entries: dict[str, dict[str, Any]] = (
        load_cache(cache_path) if use_cache else {}
    )
    cache_hits = 0
    cache_misses = 0
    cache_dirty = False

    raw_discovered = [
        (rel_path, fpath)
        for fpath, rel_path in iter_source_files(
            target,
            allowed_extensions,
            respect_gitignore=respect_gitignore,
            warnings=warnings,
        )
    ]
    known_files = {rel for rel, _ in raw_discovered}

    changed_files: set[str] = set()
    blast_1hop_files: set[str] = set()
    depends_on: dict[str, list[str]] = {}
    direct_reverse: dict[str, list[str]] = {}
    prefetched_extracts: dict[
        str, tuple[str, int, str | None, list[str], list[str], list[SymbolLocation]]
    ] = {}

    need_graph = bool(changed_only_boost or task_terms)
    if changed_only_boost:
        changed_files, git_warn = detect_git_changed_files(target, known_files, stderr)
        if git_warn:
            warnings.append(ScannerWarning(".", "git_warning", git_warn))

    if need_graph and (changed_files or task_terms):
        raw_imports_by_file: dict[str, list[str]] = {}
        for rel_path, fpath in raw_discovered:
            skel, f_raw, err_c, f_tags, r_imp, locs, hit, dirty = extract_file_with_cache(
                fpath,
                rel_path,
                cache_entries,
                use_cache=use_cache,
                warnings=warnings,
            )
            if hit:
                cache_hits += 1
            else:
                cache_misses += 1
            if dirty:
                cache_dirty = True
            raw_imports_by_file[rel_path] = r_imp
            prefetched_extracts[rel_path] = (skel, f_raw, err_c, f_tags, r_imp, locs)

        depends_on, direct_reverse = build_dependency_graph(
            raw_discovered, raw_imports_by_file
        )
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
        path_score, _ = score_file_explained(
            rel_path,
            (),
            "",
            focus_keywords,
            extra_boost=extra,
            task_terms=task_terms,
        )
        discovered.append((path_score, rel_path, fpath))

    discovered.sort(key=lambda item: (-item[0], item[1]))
    selected_paths = discovered[:max_files]
    max_file_omitted = discovered[max_files:]

    records: list[CandidateRecord] = []
    for _, rel_path, fpath in selected_paths:
        lang = LANG_BY_EXT.get(fpath.suffix.lower(), "")
        if rel_path in prefetched_extracts:
            skeleton, file_raw_chars, error_comment, tags, _, locs = prefetched_extracts[rel_path]
            tags = list(tags)
        else:
            skeleton, file_raw_chars, error_comment, tags, _, locs, hit, dirty = (
                extract_file_with_cache(
                    fpath,
                    rel_path,
                    cache_entries,
                    use_cache=use_cache,
                    warnings=warnings,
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
            add_tag(tags, "[Git Changed]")
        elif rel_path in blast_1hop_files:
            extra = 800
            add_tag(tags, "[Changed Dependent]")

        final_score, signals = score_file_explained(
            rel_path,
            tags,
            skeleton,
            focus_keywords,
            extra_boost=extra,
            task_terms=task_terms,
        )
        file_deps = tuple(depends_on.get(rel_path, ()))
        file_blast = (
            tuple(compute_blast_radius(rel_path, direct_reverse))
            if direct_reverse
            else ()
        )
        records.append(
            CandidateRecord(
                score=final_score,
                rel_path=rel_path,
                lang=lang,
                tags=tuple(tags),
                skeleton=skeleton,
                error_comment=error_comment,
                block_text="",
                raw_chars=file_raw_chars,
                signals=signals,
                symbol_locations=tuple(locs),
                depends_on=file_deps,
                imported_by=file_blast,
            )
        )

    if use_cache and cache_dirty:
        save_cache_atomic(cache_path, cache_entries)

    if task_terms and direct_reverse:
        expand_task_relationships(records, depends_on, direct_reverse, task_terms)

    for rec in records:
        rec.block_text = render_record_text(
            rec.rel_path,
            rec.lang,
            rec.tags,
            rec.skeleton,
            rec.error_comment,
            output_format=output_format,
            signals=rec.signals,
            include_task_notes=bool(task),
        )

    records.sort(key=lambda rec: (-rec.score, rec.rel_path))

    if output_format == "json":
        rendered_output, emitted_files, raw_chars, diet_chars, selected_recs, manifest = (
            _build_json_payload(
                display_root=display_root,
                task=task,
                records=records,
                max_file_omitted=max_file_omitted,
                max_tokens=max_tokens,
                max_files=max_files,
                cache_hits=cache_hits,
                cache_misses=cache_misses,
                warnings=warnings,
                include_manifest=include_manifest,
            )
        )
    else:
        chunks: list[str] = []
        diet_chars = 0
        raw_chars = 0
        emitted_files = 0
        omitted_count = 0
        omitted_tokens = 0
        omitted_dirs: Counter[str] = Counter()
        selected_recs = []
        selected_items: list[SelectedItem] = []
        omitted_items: list[OmittedItem] = []

        def append_chunk(text: str) -> None:
            nonlocal diet_chars
            chunks.append(text)
            diet_chars += len(text)

        if output_format == "tree":
            header = f"# Context Diet Tree: `{display_root}`\n\n"
        elif task:
            header = f"# Context Diet Pack: `{display_root}`\n> Task: {task}\n"
        else:
            header = f"# Context Diet Skeleton: `{display_root}`\n"

        append_chunk(header)
        non_empty_emitted = 0
        budget_exhausted = False

        for rec in records:
            if not rec.block_text:
                emitted_files += 1
                raw_chars += rec.raw_chars
                continue

            projected_tokens = (diet_chars + len(rec.block_text)) // 4
            item_tokens = estimate_tokens(rec.block_text)
            if not budget_exhausted and (non_empty_emitted == 0 or projected_tokens <= max_tokens):
                append_chunk(rec.block_text)
                emitted_files += 1
                non_empty_emitted += 1
                raw_chars += rec.raw_chars
                selected_recs.append(rec)
                selected_items.append(
                    SelectedItem(
                        path=rec.rel_path,
                        language=rec.lang,
                        score=rec.score,
                        estimated_tokens=item_tokens,
                        tags=list(rec.tags),
                        signals=[s.to_dict() for s in rec.signals],
                        selection_reason=(
                            "Forced top-1 selection within minimum output guarantee"
                            if non_empty_emitted == 1 and projected_tokens > max_tokens
                            else "Ranked within token budget"
                        ),
                        line_ranges=[loc.to_dict() for loc in rec.symbol_locations],
                        depends_on=list(rec.depends_on),
                        imported_by=list(rec.imported_by),
                    )
                )
            else:
                budget_exhausted = True
                omitted_count += 1
                omitted_tokens += item_tokens
                omitted_dirs[subdir_bucket(rec.rel_path)] += 1
                omitted_items.append(
                    OmittedItem(
                        path=rec.rel_path,
                        score=rec.score,
                        estimated_tokens=item_tokens,
                        omission_reason="exceeds_token_budget",
                        signals=[s.to_dict() for s in rec.signals],
                    )
                )

        for pre_score, rel_path, fpath in max_file_omitted:
            omitted_count += 1
            omitted_dirs[subdir_bucket(rel_path)] += 1
            est_tok = 0
            try:
                est_tok = fpath.stat().st_size // 4
                omitted_tokens += est_tok
            except OSError:
                pass
            omitted_items.append(
                OmittedItem(
                    path=rel_path,
                    score=pre_score,
                    estimated_tokens=est_tok,
                    omission_reason="exceeds_max_files",
                )
            )

        if omitted_count > 0:
            append_chunk(format_omitted_footer(omitted_count, omitted_tokens, omitted_dirs))

        rendered_output = "".join(chunks)
        manifest = build_manifest(
            root=display_root,
            task=task,
            max_tokens=max_tokens,
            max_files=max_files,
            estimated_raw_tokens=raw_chars // 4,
            estimated_diet_tokens=diet_chars // 4,
            cache_hits=cache_hits,
            cache_misses=cache_misses,
            selected=selected_items,
            omitted=omitted_items,
            warnings=warnings,
        )

    pack = ContextPack(
        root=display_root,
        task=task,
        output_format=output_format,
        rendered_output=rendered_output,
        manifest=manifest,
        selected_records=selected_recs,
        changed_files=sorted(changed_files),
        warnings=warnings,
    )
    return pack, emitted_files, raw_chars, diet_chars, cache_hits, cache_misses


def explain_selection(
    target: Path,
    *,
    task: str | None = None,
    paths: list[str] | None = None,
    max_files: int = DEFAULT_MAX_FILES,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    focus_keywords: tuple[str, ...] = (),
    respect_gitignore: bool = True,
    changed_only_boost: bool = False,
    use_cache: bool = True,
    local_cache: bool = False,
) -> dict[str, Any]:
    """Return manifest explanations, optionally filtered to specific file paths."""
    pack, _, _, _, _, _ = build_context_pack(
        target,
        task=task,
        max_files=max_files,
        max_tokens=max_tokens,
        focus_keywords=focus_keywords,
        respect_gitignore=respect_gitignore,
        output_format="json",
        use_cache=use_cache,
        local_cache=local_cache,
        changed_only_boost=changed_only_boost,
        include_manifest=True,
    )
    manifest_dict = pack.manifest.to_dict()
    if paths:
        norm_targets = {p.replace("\\", "/").lstrip("./") for p in paths}
        manifest_dict["selected"] = [
            item for item in manifest_dict["selected"] if item["path"] in norm_targets
        ]
        manifest_dict["omitted"] = [
            item for item in manifest_dict["omitted"] if item["path"] in norm_targets
        ]
    return manifest_dict


def run_extraction(
    target: Path,
    *,
    task: str | None = None,
    max_files: int = DEFAULT_MAX_FILES,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    focus_keywords: tuple[str, ...] = (),
    respect_gitignore: bool = True,
    output_format: str = "markdown",
    use_cache: bool = True,
    local_cache: bool = False,
    changed_only_boost: bool = False,
    include_manifest: bool = False,
    out: TextIO | None = None,
    err: TextIO | None = None,
    show_stats: bool = False,
    allowed_extensions: frozenset[str] | None = None,
) -> tuple[int, int, int]:
    """Run extraction or task-aware context pack and stream to stdout."""
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr

    if output_format not in VALID_FORMATS:
        stderr.write(f"[Context Diet] Error: unsupported format '{output_format}'.\n")
        return 0, 0, 0

    if not target.exists():
        stderr.write(f"[Context Diet] Path not found: {target.as_posix()}\n")
        return 0, 0, 0

    pack, emitted_files, raw_chars, diet_chars, cache_hits, cache_misses = build_context_pack(
        target,
        task=task,
        max_files=max_files,
        max_tokens=max_tokens,
        focus_keywords=focus_keywords,
        respect_gitignore=respect_gitignore,
        output_format=output_format,
        use_cache=use_cache,
        local_cache=local_cache,
        changed_only_boost=changed_only_boost,
        include_manifest=include_manifest,
        allowed_extensions=allowed_extensions,
        err=stderr,
    )

    stdout.write(pack.rendered_output)

    if show_stats:
        raw_tokens = raw_chars // 4
        diet_tokens = diet_chars // 4
        saved_pct = (
            ((raw_tokens - diet_tokens) / raw_tokens) * 100.0
            if raw_tokens > 0
            else 0.0
        )
        stderr.write(
            f"[Context Diet] Files: {emitted_files} | "
            f"Raw tokens: {raw_tokens} | "
            f"Diet tokens: {diet_tokens} | "
            f"Saved: {saved_pct:.1f}% | "
            f"Cache: {cache_hits} hits, {cache_misses} misses\n"
        )

    return emitted_files, raw_chars, diet_chars
