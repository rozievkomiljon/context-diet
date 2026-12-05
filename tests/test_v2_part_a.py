"""v2.0.0 Part A unit tests: --symbol slicing, --deps blast radius, and --changed git context."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "extract_skeleton.py"


class TestSurgicalSymbolSlicing(unittest.TestCase):
    """Tests for --symbol across Python, TypeScript, and Rust."""

    def test_python_decorated_class_method_and_unrelated_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target_file = root / "exams.py"
            target_file.write_text(
                "def unrelated_before() -> int:\n"
                "    return 111\n"
                "\n"
                "@dataclass\n"
                "class TestSession:\n"
                "    score: float\n"
                "\n"
                "    @property\n"
                "    def calculate_band(self) -> float:\n"
                "        raw_band = self.score * 9.0\n"
                "        return round(raw_band, 1)\n"
                "\n"
                "def unrelated_after() -> int:\n"
                "    return 999\n",
                encoding="utf-8",
            )

            # Dotted Class.method lookup
            proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--symbol", "TestSession.calculate_band"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("## `exams.py` (`L8-L11`)", proc.stdout)
            self.assertIn("@property", proc.stdout)
            self.assertIn("raw_band = self.score * 9.0", proc.stdout)
            self.assertNotIn("unrelated_before", proc.stdout)
            self.assertNotIn("unrelated_after", proc.stdout)

            # Whole class lookup in JSON format
            proc_json = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--symbol", "TestSession", "--format", "json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(proc_json.returncode, 0, msg=proc_json.stderr)
            data = json.loads(proc_json.stdout)
            self.assertEqual(data["meta"]["matches_count"], 1)
            match = data["matches"][0]
            self.assertEqual(match["line_range"], "L4-L11")
            self.assertIn("@dataclass", match["code"])
            self.assertIn("def calculate_band", match["code"])

    def test_typescript_and_rust_symbol_slicing_and_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.ts").write_text(
                "export function noise(): void {\n"
                "  console.log('noise_body');\n"
                "}\n\n"
                "export class AuthService {\n"
                "  @Trace()\n"
                "  async verify(token: string): Promise<boolean> {\n"
                "    const valid = token.startsWith('Bearer ');\n"
                "    return valid;\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            (root / "repo.rs").write_text(
                "fn ignored_rust() { let _x = 1; }\n\n"
                "pub struct ExamRepo {\n"
                "    pub count: usize,\n"
                "}\n\n"
                "impl ExamRepo {\n"
                "    #[inline]\n"
                "    pub fn find_by_id(&self, id: u64) -> Option<u64> {\n"
                "        let found = id + self.count as u64;\n"
                "        Some(found)\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )

            ts_proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--symbol", "AuthService.verify"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(ts_proc.returncode, 0, msg=ts_proc.stderr)
            self.assertIn("## `auth.ts` (`L6-L10`)", ts_proc.stdout)
            self.assertIn("@Trace()", ts_proc.stdout)
            self.assertIn("token.startsWith('Bearer ')", ts_proc.stdout)
            self.assertNotIn("noise_body", ts_proc.stdout)

            rs_proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--symbol", "ExamRepo.find_by_id"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(rs_proc.returncode, 0, msg=rs_proc.stderr)
            self.assertIn("## `repo.rs` (`L8-L12`)", rs_proc.stdout)
            self.assertIn("#[inline]", rs_proc.stdout)
            self.assertIn("let found = id + self.count as u64;", rs_proc.stdout)
            self.assertNotIn("ignored_rust", rs_proc.stdout)

            missing_proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--symbol", "DoesNotExist"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(missing_proc.returncode, 1)
            self.assertIn("not found", missing_proc.stderr)


class TestDependencyBlastRadiusGraph(unittest.TestCase):
    """Tests for --deps direct imports and transitive blast radius."""

    def test_python_and_ts_multihop_deps_markdown_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "core").mkdir()
            (root / "core" / "__init__.py").write_text("", encoding="utf-8")
            (root / "core" / "base.py").write_text("BASE_ID = 1\n", encoding="utf-8")
            (root / "core" / "models.py").write_text(
                "from .base import BASE_ID\nclass Exam:\n    id = BASE_ID\n",
                encoding="utf-8",
            )
            (root / "services").mkdir()
            (root / "services" / "__init__.py").write_text("", encoding="utf-8")
            (root / "services" / "exam_svc.py").write_text(
                "from core.models import Exam\ndef get_exam():\n    return Exam\n",
                encoding="utf-8",
            )
            (root / "api").mkdir()
            (root / "api" / "views.py").write_text(
                "from services import exam_svc\ndef view():\n    return exam_svc.get_exam()\n",
                encoding="utf-8",
            )

            # TS/JS chain
            (root / "web").mkdir()
            (root / "web" / "types.ts").write_text("export interface Item { id: string }\n", encoding="utf-8")
            (root / "web" / "client.ts").write_text(
                "import type { Item } from './types';\nexport const getItem = (): Item => ({ id: '1' });\n",
                encoding="utf-8",
            )
            (root / "web" / "page.tsx").write_text(
                "import { getItem } from './client';\nexport const Page = () => getItem();\n",
                encoding="utf-8",
            )

            # Python 2-hop blast radius in JSON
            py_proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--deps", "core/models.py", "--format", "json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(py_proc.returncode, 0, msg=py_proc.stderr)
            py_data = json.loads(py_proc.stdout)
            self.assertEqual(py_data["depends_on"], ["core/base.py"])
            self.assertEqual(
                py_data["imported_by"],
                [
                    {"path": "services/exam_svc.py", "depth": 1},
                    {"path": "api/views.py", "depth": 2},
                ],
            )

            # TS/JS 2-hop blast radius in Markdown
            ts_proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--deps", "web/types.ts"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(ts_proc.returncode, 0, msg=ts_proc.stderr)
            self.assertIn("- `web/client.ts` (depth 1)", ts_proc.stdout)
            self.assertIn("- `web/page.tsx` (depth 2)", ts_proc.stdout)


class TestGitChangedAwareness(unittest.TestCase):
    """Tests for --changed boosting modified files and 1-hop reverse dependents."""

    def _run_git(self, cwd: Path, *args: str) -> None:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"git {' '.join(args)} failed: {proc.stderr}")

    def test_changed_boosts_modified_file_and_reverse_dependent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._run_git(root, "init", "-b", "main")
            self._run_git(root, "config", "user.name", "Test User")
            self._run_git(root, "config", "user.email", "test@example.com")

            (root / "z_core.py").write_text("def core_fn() -> int:\n    return 1\n", encoding="utf-8")
            (root / "m_consumer.py").write_text(
                "from z_core import core_fn\ndef use_core() -> int:\n    return core_fn()\n",
                encoding="utf-8",
            )
            # Tier 1 unrelated model that would normally outrank Tier 2 z_core/m_consumer
            (root / "models.py").write_text(
                "from django.db import models\nclass Unrelated(models.Model):\n    name: str\n",
                encoding="utf-8",
            )

            self._run_git(root, "add", "-A")
            self._run_git(root, "commit", "-m", "initial commit")

            # Modify z_core.py in working tree (unstaged modification)
            (root / "z_core.py").write_text("def core_fn() -> int:\n    return 2\n", encoding="utf-8")

            proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--changed", "--no-cache"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

            pos_changed = proc.stdout.index("## `z_core.py` [Git Changed]")
            pos_dependent = proc.stdout.index("## `m_consumer.py` [Changed Dependent]")
            pos_unrelated = proc.stdout.index("## `models.py` [Django Models]")

            self.assertLess(pos_changed, pos_dependent)
            self.assertLess(pos_dependent, pos_unrelated)

    def test_changed_outside_git_repo_warns_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("APP = 1\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--changed", "--no-cache"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(proc.returncode, 0)
            self.assertIn("Warning:", proc.stderr)
            self.assertIn("APP = 1", proc.stdout)


if __name__ == "__main__":
    unittest.main()
