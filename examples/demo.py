#!/usr/bin/env python3
"""Reproducible end-to-end demo of Context Diet 2.0 on the Django benchmark fixture."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "extract_skeleton.py"
FIXTURE = REPO_ROOT / "benchmarks" / "fixtures" / "django_app"


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )


def main() -> int:
    print("=== 1. Repository Tree Scan ===")
    tree_proc = _run([str(FIXTURE), "--format", "tree", "--no-cache", "--stats"])
    print(tree_proc.stdout.strip())
    print(tree_proc.stderr.strip())

    print("\n=== 2. Task-Aware Context Pack (Markdown, --max-tokens 560) ===")
    md_proc = _run([
        str(FIXTURE),
        "--task",
        "Validate password reset tokens in the Django accounts application",
        "--max-tokens",
        "560",
        "--no-cache",
        "--stats",
    ])
    print(md_proc.stdout.strip())
    print(md_proc.stderr.strip())

    print("\n=== 3. Machine-Readable Manifest Summary (--format json --manifest) ===")
    json_proc = _run([
        str(FIXTURE),
        "--task",
        "Validate password reset tokens in the Django accounts application",
        "--max-tokens",
        "560",
        "--format",
        "json",
        "--manifest",
        "--no-cache",
    ])
    payload = json.loads(json_proc.stdout)
    manifest = payload["manifest"]
    print(json.dumps({
        "schema_version": manifest["schema_version"],
        "budget": manifest["budget"],
        "selected": [
            {"path": item["path"], "score": item["score"], "signals": item["signals"]}
            for item in manifest["selected"]
        ],
        "omitted": manifest["omitted"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
