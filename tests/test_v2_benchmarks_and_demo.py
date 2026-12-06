"""Phase 4 verification tests for reproducible benchmarks and demo script."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestBenchmarksAndDemo(unittest.TestCase):
    """Verify benchmark suite and demo script run cleanly with accurate output."""

    def test_benchmarks_json_runs_and_achieves_recall(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "benchmarks" / "run_benchmarks.py"), "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["token_estimation_method"], "chars_div_4")
        self.assertEqual(len(data["scenarios"]), 3)
        for scenario in data["scenarios"]:
            self.assertGreater(scenario["recall"], 0.0)
            self.assertGreater(scenario["warm_cache"]["hits"], 0)
            self.assertEqual(scenario["warm_cache"]["misses"], 0)
            self.assertEqual(scenario["warnings"], [])

    def test_demo_script_runs_cleanly(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "examples" / "demo.py")],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("=== 1. Repository Tree Scan ===", proc.stdout)
        self.assertIn("=== 2. Task-Aware Context Pack", proc.stdout)
        self.assertIn("=== 3. Machine-Readable Manifest Summary", proc.stdout)


if __name__ == "__main__":
    unittest.main()
