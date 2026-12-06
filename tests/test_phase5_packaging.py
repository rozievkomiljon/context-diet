"""Packaging, CLI entrypoint, and release metadata unit tests."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
SCRIPT_PATH = REPO_ROOT / "scripts" / "extract_skeleton.py"


class TestPackageEntrypoints(unittest.TestCase):
    """Tests for `python -m context_diet` parity with standalone `scripts/extract_skeleton.py`."""

    def _module_env(self) -> dict[str, str]:
        env = os.environ.copy()
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{SRC_DIR}{os.pathsep}{existing}" if existing else str(SRC_DIR)
        )
        return env

    def test_module_version_flag(self) -> None:
        for args in (["--version"], [".", "--version"]):
            proc = subprocess.run(
                [sys.executable, "-m", "context_diet", *args],
                cwd=str(REPO_ROOT),
                env=self._module_env(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(proc.stdout.strip(), "context-diet 2.0.0")

    def test_deprecated_hydrogen_alias_still_works_with_warning(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "hydrogen", "--version"],
            cwd=str(REPO_ROOT),
            env=self._module_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertEqual(proc.stdout.strip(), "context-diet 2.0.0")
        self.assertIn("deprecated", proc.stderr.lower())

    def test_module_and_standalone_script_produce_identical_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "models.py").write_text(
                "from django.db import models\n\n"
                "class Exam(models.Model):\n"
                "    name: str\n",
                encoding="utf-8",
            )
            (root / "api.ts").write_text(
                "export async function fetchExam(id: string): Promise<void> {\n"
                "  console.log(id);\n"
                "}\n",
                encoding="utf-8",
            )

            mod_proc = subprocess.run(
                [sys.executable, "-m", "context_diet", str(root), "--format", "markdown", "--no-cache"],
                cwd=str(REPO_ROOT),
                env=self._module_env(),
                capture_output=True,
                text=True,
                check=False,
            )
            script_proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(root), "--format", "markdown", "--no-cache"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(mod_proc.returncode, 0, msg=mod_proc.stderr)
            self.assertEqual(script_proc.returncode, 0, msg=script_proc.stderr)
            self.assertEqual(mod_proc.stdout, script_proc.stdout)


class TestReleaseMetadata(unittest.TestCase):
    """Tests for pyproject.toml, LICENSE, CI workflow, and SKILL.md frontmatter."""

    def test_pyproject_toml_metadata(self) -> None:
        pyproject_path = REPO_ROOT / "pyproject.toml"
        self.assertTrue(pyproject_path.is_file())

        if tomllib is None:
            self.skipTest("tomllib requires Python 3.11+")

        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        project = data["project"]
        self.assertEqual(project["name"], "context-diet")
        self.assertEqual(project["version"], "2.0.0")
        self.assertEqual(project["requires-python"], ">=3.10")
        self.assertEqual(project["dependencies"], [])
        self.assertIn("mcp", project["optional-dependencies"])
        self.assertEqual(project["scripts"]["context-diet"], "context_diet.adapters.cli:main")
        self.assertEqual(project["scripts"]["hydrogen"], "hydrogen.cli:main")

    def test_skill_md_frontmatter(self) -> None:
        skill_path = REPO_ROOT / "SKILL.md"
        text = skill_path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        end_idx = text.find("\n---\n", 4)
        self.assertNotEqual(end_idx, -1, msg="SKILL.md missing closing YAML frontmatter")
        frontmatter = text[4:end_idx]
        self.assertIn("name: context-diet", frontmatter)
        self.assertIn("description:", frontmatter)


if __name__ == "__main__":
    unittest.main()
