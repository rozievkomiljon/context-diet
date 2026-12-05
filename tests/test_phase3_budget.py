"""Phase 3 unit tests: .gitignore support, architectural ranking, --focus, and --max-tokens."""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import extract_skeleton  # noqa: E402


class TestGitIgnoreSupport(unittest.TestCase):
    """Tests for root/nested .gitignore rules, negations, and --no-gitignore."""

    def test_gitignore_wildcards_dirs_anchored_negation_and_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text(
                "# Comments and blank lines should be ignored\n"
                "\n"
                "*.min.js\n"
                "*.gen.py\n"
                "!important.gen.py\n"
                "temp/\n"
                "!temp/keep.py\n"
                "/root_only.py\n",
                encoding="utf-8",
            )

            # Should be kept
            (root / "app.py").write_text("APP_OK = 1\n", encoding="utf-8")
            (root / "important.gen.py").write_text("KEEP_GEN = 1\n", encoding="utf-8")
            (root / "sub").mkdir()
            (root / "sub" / "root_only.py").write_text("SUB_ROOT_ONLY_KEPT = 1\n", encoding="utf-8")
            (root / "sub" / ".gitignore").write_text("local_secret.py\n", encoding="utf-8")
            (root / "sub" / "local_secret.py").write_text("LOCAL_SECRET_SKIPPED = 1\n", encoding="utf-8")

            # Should be ignored
            (root / "bundle.min.js").write_text("export const MINIFIED = 1;\n", encoding="utf-8")
            (root / "auto.gen.py").write_text("AUTO_GEN_SKIPPED = 1\n", encoding="utf-8")
            (root / "root_only.py").write_text("ROOT_ONLY_SKIPPED = 1\n", encoding="utf-8")

            temp_dir = root / "temp"
            temp_dir.mkdir()
            (temp_dir / "drop.py").write_text("TEMP_DROP_SKIPPED = 1\n", encoding="utf-8")
            (temp_dir / "keep.py").write_text("TEMP_KEEP_OK = 1\n", encoding="utf-8")

            # Default: respect .gitignore
            out_buf = io.StringIO()
            extract_skeleton.run_extraction(root, out=out_buf, respect_gitignore=True)
            stdout = out_buf.getvalue()

            self.assertIn("APP_OK = 1", stdout)
            self.assertIn("KEEP_GEN = 1", stdout)
            self.assertIn("SUB_ROOT_ONLY_KEPT = 1", stdout)
            self.assertIn("TEMP_KEEP_OK = 1", stdout)

            self.assertNotIn("MINIFIED", stdout)
            self.assertNotIn("AUTO_GEN_SKIPPED", stdout)
            self.assertNotIn("ROOT_ONLY_SKIPPED", stdout)
            self.assertNotIn("TEMP_DROP_SKIPPED", stdout)
            self.assertNotIn("LOCAL_SECRET_SKIPPED", stdout)

            # Override with --no-gitignore via CLI
            script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"
            proc = subprocess.run(
                [sys.executable, str(script_path), str(root), "--no-gitignore"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("MINIFIED = 1;", proc.stdout)
            self.assertIn("AUTO_GEN_SKIPPED = 1", proc.stdout)
            self.assertIn("ROOT_ONLY_SKIPPED = 1", proc.stdout)
            self.assertIn("TEMP_DROP_SKIPPED = 1", proc.stdout)
            self.assertIn("LOCAL_SECRET_SKIPPED = 1", proc.stdout)


class TestArchitecturalRankingAndFocus(unittest.TestCase):
    """Tests for deterministic architectural scoring and --focus boosting."""

    def test_ranking_places_models_routes_before_services_before_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Deliberately name directories alphabetically backwards relative to tier
            (root / "a_tests").mkdir()
            (root / "a_tests" / "test_billing.py").write_text(
                "def test_charge() -> None:\n    pass\n",
                encoding="utf-8",
            )
            (root / "m_domain").mkdir()
            (root / "m_domain" / "services.py").write_text(
                "def process_charge() -> None:\n    pass\n",
                encoding="utf-8",
            )
            (root / "z_core").mkdir()
            (root / "z_core" / "models.py").write_text(
                "from django.db import models\n"
                "class Invoice(models.Model):\n"
                "    amount: int\n",
                encoding="utf-8",
            )

            out_buf = io.StringIO()
            extract_skeleton.run_extraction(root, out=out_buf)
            stdout = out_buf.getvalue()

            pos_model = stdout.index("## `z_core/models.py` [Django Models]")
            pos_service = stdout.index("## `m_domain/services.py`")
            pos_test = stdout.index("## `a_tests/test_billing.py`")

            self.assertLess(pos_model, pos_service)
            self.assertLess(pos_service, pos_test)

    def test_focus_boosts_matching_service_ahead_of_unrelated_models(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "billing").mkdir()
            (root / "billing" / "models.py").write_text(
                "class Payment:\n    amount: int\n",
                encoding="utf-8",
            )
            (root / "analytics").mkdir()
            (root / "analytics" / "irt_helpers.py").write_text(
                "def calibrate_rasch_theta(responses: list[int]) -> float:\n"
                "    return 0.0\n",
                encoding="utf-8",
            )

            out_buf = io.StringIO()
            extract_skeleton.run_extraction(
                root,
                focus_keywords=extract_skeleton.parse_focus_keywords("exam,rasch"),
                out=out_buf,
            )
            stdout = out_buf.getvalue()

            pos_rasch = stdout.index("## `analytics/irt_helpers.py`")
            pos_billing = stdout.index("## `billing/models.py`")
            self.assertLess(pos_rasch, pos_billing)


class TestTokenBudgetAndOmittedFooter(unittest.TestCase):
    """Tests for --max-tokens budget enforcement and omitted-files summary footer."""

    def test_max_tokens_enforces_budget_and_emits_accurate_footer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "core").mkdir()
            (root / "core" / "models.py").write_text(
                "class CoreModel:\n    id: int\n",
                encoding="utf-8",
            )
            (root / "billing").mkdir()
            for idx in range(4):
                funcs = "\n".join(
                    f"def billing_action_{idx}_{j}(user_id: int, amount: float) -> bool:\n    return True\n"
                    for j in range(6)
                )
                (root / "billing" / f"service_{idx}.py").write_text(funcs, encoding="utf-8")

            script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"
            proc = subprocess.run(
                [sys.executable, str(script_path), str(root), "--max-tokens", "120", "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

            # Top-1 Tier 1 file must be included
            self.assertIn("## `core/models.py`", proc.stdout)
            # Footer must summarize omitted files and point to billing/
            self.assertIn("Omitted Files Summary", proc.stdout)
            self.assertIn("4 file(s) omitted", proc.stdout)
            self.assertIn("`billing` (4)", proc.stdout)
            self.assertIn("--focus", proc.stdout)
            self.assertIn("Files: 1", proc.stderr)

    def test_tiny_max_tokens_still_includes_top1_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.py").write_text(
                "def bootstrap(env: str) -> None:\n    pass\n",
                encoding="utf-8",
            )
            (root / "extra.py").write_text(
                "def secondary() -> None:\n    pass\n",
                encoding="utf-8",
            )

            out_buf = io.StringIO()
            files, _, _ = extract_skeleton.run_extraction(
                root,
                max_tokens=5,
                out=out_buf,
            )
            stdout = out_buf.getvalue()
            self.assertEqual(files, 1)
            self.assertIn("## `main.py`", stdout)
            self.assertNotIn("## `extra.py`", stdout)
            self.assertIn("1 file(s) omitted", stdout)


if __name__ == "__main__":
    unittest.main()
