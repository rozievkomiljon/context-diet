"""Versioned machine-readable context selection manifest builder."""

from __future__ import annotations

from context_diet.models import (
    MANIFEST_VERSION,
    TOKEN_ESTIMATION_METHOD,
    TOKEN_ESTIMATION_NOTE,
    Manifest,
    OmittedItem,
    ScannerWarning,
    SelectedItem,
)


def build_manifest(
    *,
    root: str,
    task: str | None,
    max_tokens: int,
    max_files: int,
    estimated_raw_tokens: int,
    estimated_diet_tokens: int,
    cache_hits: int,
    cache_misses: int,
    selected: list[SelectedItem],
    omitted: list[OmittedItem],
    warnings: list[ScannerWarning],
) -> Manifest:
    """Construct a versioned Manifest explaining every selection, omission, and warning."""
    return Manifest(
        schema_version=MANIFEST_VERSION,
        root=root,
        task=task,
        token_estimation_method=TOKEN_ESTIMATION_METHOD,
        token_estimation_note=TOKEN_ESTIMATION_NOTE,
        max_tokens=max_tokens,
        max_files=max_files,
        estimated_raw_tokens=estimated_raw_tokens,
        estimated_diet_tokens=estimated_diet_tokens,
        files_selected_count=len(selected),
        files_omitted_count=len(omitted),
        cache_hits=cache_hits,
        cache_misses=cache_misses,
        selected=selected,
        omitted=omitted,
        warnings=warnings,
    )
