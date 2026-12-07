#!/usr/bin/env python3
"""Reproducible benchmark suite for Context Diet 2.0 across Python/Django, TS/Next.js, and Rust/Tauri."""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from context_diet.core.budget import estimate_tokens  # noqa: E402
from context_diet.core.pack import build_context_pack  # noqa: E402
from context_diet.core.scanner import iter_source_files, resolve_cache_path  # noqa: E402
from context_diet.models import TOKEN_ESTIMATION_METHOD, TOKEN_ESTIMATION_NOTE  # noqa: E402


@dataclass(frozen=True)
class BenchmarkScenario:
    """Single reproducible fixture benchmark specification."""

    name: str
    fixture_rel: str
    task: str
    max_tokens: int
    expected_relevant: frozenset[str]


SCENARIOS: tuple[BenchmarkScenario, ...] = (
    BenchmarkScenario(
        name="Python / Django",
        fixture_rel="benchmarks/fixtures/django_app",
        task="Validate password reset tokens in the Django accounts application",
        max_tokens=560,
        expected_relevant=frozenset({
            "accounts/password_reset.py",
            "accounts/tokens.py",
            "accounts/models.py",
            "accounts/urls.py",
        }),
    ),
    BenchmarkScenario(
        name="TypeScript / Next.js",
        fixture_rel="benchmarks/fixtures/nextjs_app",
        task="Fix session cookie verification in Next.js API route",
        max_tokens=300,
        expected_relevant=frozenset({
            "src/lib/session.ts",
            "src/app/api/sessions/route.ts",
        }),
    ),
    BenchmarkScenario(
        name="Rust / Tauri",
        fixture_rel="benchmarks/fixtures/tauri_app",
        task="Validate score in submit_exam_result Tauri command",
        max_tokens=280,
        expected_relevant=frozenset({
            "src-tauri/src/commands.rs",
            "src-tauri/src/models.rs",
        }),
    ),
)


def run_scenario(scenario: BenchmarkScenario) -> dict[str, Any]:
    """Execute cold + warm benchmark runs for a pinned fixture scenario."""
    fixture_dir = REPO_ROOT / scenario.fixture_rel
    cache_file = resolve_cache_path(fixture_dir, local_cache=False)
    if cache_file.exists():
        cache_file.unlink()

    all_files = list(iter_source_files(fixture_dir, respect_gitignore=True))
    total_raw_text = "".join(fpath.read_text(encoding="utf-8") for fpath, _ in all_files)
    raw_bytes = len(total_raw_text.encode("utf-8"))
    est_raw_tokens = estimate_tokens(total_raw_text)

    # Cold run (populates temp cache)
    t0 = time.perf_counter()
    cold_pack, _, _, _, cold_hits, cold_misses = build_context_pack(
        fixture_dir,
        task=scenario.task,
        max_tokens=scenario.max_tokens,
        output_format="markdown",
        use_cache=True,
        local_cache=False,
    )
    cold_ms = (time.perf_counter() - t0) * 1000.0

    # Warm run (reads temp cache)
    t1 = time.perf_counter()
    warm_pack, _, _, _, warm_hits, warm_misses = build_context_pack(
        fixture_dir,
        task=scenario.task,
        max_tokens=scenario.max_tokens,
        output_format="markdown",
        use_cache=True,
        local_cache=False,
    )
    warm_ms = (time.perf_counter() - t1) * 1000.0

    selected_paths = {item.path for item in warm_pack.manifest.selected}
    true_positives = selected_paths & scenario.expected_relevant
    recall = (
        len(true_positives) / len(scenario.expected_relevant)
        if scenario.expected_relevant
        else 1.0
    )
    precision = len(true_positives) / len(selected_paths) if selected_paths else 0.0

    selected_bytes = len(warm_pack.rendered_output.encode("utf-8"))
    est_selected_tokens = estimate_tokens(warm_pack.rendered_output)
    reduction_pct = (
        ((est_raw_tokens - est_selected_tokens) / est_raw_tokens) * 100.0
        if est_raw_tokens > 0
        else 0.0
    )

    return {
        "scenario": scenario.name,
        "fixture": scenario.fixture_rel,
        "task": scenario.task,
        "total_files": len(all_files),
        "selected_files": sorted(selected_paths),
        "omitted_files": [o.path for o in warm_pack.manifest.omitted],
        "expected_relevant": sorted(scenario.expected_relevant),
        "raw_bytes": raw_bytes,
        "selected_bytes": selected_bytes,
        "estimated_raw_tokens": est_raw_tokens,
        "estimated_selected_tokens": est_selected_tokens,
        "estimated_reduction_pct": round(reduction_pct, 1),
        "recall": round(recall, 3),
        "precision": round(precision, 3),
        "cold_ms": round(cold_ms, 2),
        "warm_ms": round(warm_ms, 2),
        "cold_cache": {"hits": cold_hits, "misses": cold_misses},
        "warm_cache": {"hits": warm_hits, "misses": warm_misses},
        "warnings": [w.to_dict() for w in cold_pack.warnings],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run reproducible Context Diet benchmarks.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    results = [run_scenario(s) for s in SCENARIOS]
    report = {
        "token_estimation_method": TOKEN_ESTIMATION_METHOD,
        "token_estimation_note": TOKEN_ESTIMATION_NOTE,
        "scenarios": results,
    }

    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    print("Context Diet Reproducible Benchmarks")
    print(f"Token estimation method: {TOKEN_ESTIMATION_METHOD} ({TOKEN_ESTIMATION_NOTE})\n")
    header = (
        "| Scenario | Files (Sel/Tot) | Raw Est. Tokens | Selected Est. Tokens | "
        "Est. Reduction | Recall | Precision | Cold (ms) | Warm (ms) | Warm Cache |"
    )
    sep = "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |"
    print(header)
    print(sep)
    for r in results:
        sel_cnt = len(r["selected_files"])
        tot_cnt = r["total_files"]
        wc = r["warm_cache"]
        print(
            f"| {r['scenario']} | {sel_cnt}/{tot_cnt} | "
            f"{r['estimated_raw_tokens']} | {r['estimated_selected_tokens']} | "
            f"{r['estimated_reduction_pct']:.1f}% | {r['recall']:.2f} | {r['precision']:.2f} | "
            f"{r['cold_ms']:.2f} | {r['warm_ms']:.2f} | {wc['hits']}h/{wc['misses']}m |"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
