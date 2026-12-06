"""Phase 2 tests: Task-aware selection, Context Pack, Manifest, and Security Boundaries."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"

sys.path.insert(0, str(SRC_DIR))

from context_diet.core.pack import build_context_pack, explain_selection  # noqa: E402
from context_diet.core.scanner import is_sensitive_filename, is_within_root  # noqa: E402


class TestTaskAwareContextPackAndManifest(unittest.TestCase):
    """Tests for --task selection, explainable ranking, and versioned manifest."""

    def _module_env(self) -> dict[str, str]:
        env = os.environ.copy()
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{SRC_DIR}{os.pathsep}{existing}" if existing else str(SRC_DIR)
        return env

    def _create_django_fixture(self, root: Path) -> None:
        (root / "accounts").mkdir()
        (root / "accounts" / "__init__.py").write_text("", encoding="utf-8")
        (root / "accounts" / "models.py").write_text(
            "from django.db import models\n\n"
            "class UserAccount(models.Model):\n"
            "    email = models.EmailField()\n",
            encoding="utf-8",
        )
        (root / "accounts" / "token_utils.py").write_text(
            "def generate_one_time_code(user_id: int) -> str:\n"
            "    return f'code-{user_id}'\n",
            encoding="utf-8",
        )
        (root / "accounts" / "password_reset.py").write_text(
            "from .models import UserAccount\n"
            "from .token_utils import generate_one_time_code\n\n"
            "def initiate_password_reset(email: str) -> str:\n"
            "    return generate_one_time_code(1)\n",
            encoding="utf-8",
        )
        (root / "accounts" / "urls.py").write_text(
            "from django.urls import path\n"
            "from . import password_reset\n\n"
            "urlpatterns = [\n"
            "    path('password-reset/', password_reset.initiate_password_reset, name='password-reset'),\n"
            "]\n",
            encoding="utf-8",
        )

        (root / "billing").mkdir()
        (root / "billing" / "__init__.py").write_text("", encoding="utf-8")
        (root / "billing" / "models.py").write_text(
            "from django.db import models\n\n"
            "class Invoice(models.Model):\n"
            "    amount = models.IntegerField()\n",
            encoding="utf-8",
        )
        (root / "billing" / "services.py").write_text(
            "def charge_card(invoice_id: int) -> bool:\n"
            "    return True\n",
            encoding="utf-8",
        )

        (root / "tests").mkdir()
        (root / "tests" / "test_password_reset.py").write_text(
            "from accounts.password_reset import initiate_password_reset\n\n"
            "def test_reset_flow() -> None:\n"
            "    assert initiate_password_reset('a@b.com')\n",
            encoding="utf-8",
        )
        (root / "tests" / "test_billing.py").write_text(
            "from billing.services import charge_card\n\n"
            "def test_charge() -> None:\n"
            "    assert charge_card(1)\n",
            encoding="utf-8",
        )

    def test_task_aware_cli_json_manifest_and_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_django_fixture(root)

            cmd = [
                sys.executable,
                "-m",
                "context_diet",
                str(root),
                "--task",
                "Add password reset to the Django application",
                "--max-tokens",
                "6000",
                "--format",
                "json",
                "--no-cache",
            ]
            p1 = subprocess.run(
                cmd,
                cwd=str(REPO_ROOT),
                env=self._module_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            p2 = subprocess.run(
                cmd,
                cwd=str(REPO_ROOT),
                env=self._module_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(p1.returncode, 0, msg=p1.stderr)
            self.assertEqual(p1.stdout, p2.stdout)

            data = json.loads(p1.stdout)
            self.assertEqual(data["meta"]["task"], "Add password reset to the Django application")
            self.assertEqual(data["meta"]["token_estimation_method"], "chars_div_4")
            self.assertIn("not an exact model tokenizer", data["meta"]["token_estimation_note"])

            manifest = data["manifest"]
            self.assertEqual(manifest["schema_version"], "2.0")
            selected_paths = [item["path"] for item in manifest["selected"]]

            # Password reset module, urls, dependency neighbor, and related test outrank billing
            self.assertIn("accounts/password_reset.py", selected_paths)
            self.assertIn("accounts/token_utils.py", selected_paths)
            self.assertLess(
                selected_paths.index("accounts/password_reset.py"),
                selected_paths.index("billing/services.py"),
            )
            self.assertLess(
                selected_paths.index("tests/test_password_reset.py"),
                selected_paths.index("tests/test_billing.py"),
            )

            # Verify explainable signal sums and genuine line ranges
            for item in manifest["selected"]:
                sig_sum = sum(s["delta"] for s in item["signals"])
                self.assertEqual(sig_sum, item["score"])
                if item["path"] == "accounts/password_reset.py":
                    self.assertTrue(
                        any(lr["name"] == "initiate_password_reset" for lr in item["line_ranges"])
                    )

            # Verify token_utils got dependency neighbor signal
            tok_entry = next(
                i for i in manifest["selected"] if i["path"] == "accounts/token_utils.py"
            )
            self.assertTrue(
                any(s["name"] == "task_dependency_neighbor" for s in tok_entry["signals"])
            )

    def test_task_markdown_and_budget_omissions_in_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_django_fixture(root)

            pack, _, _, _, _, _ = build_context_pack(
                root,
                task="Add password reset",
                max_tokens=200,
                output_format="markdown",
                use_cache=False,
            )
            self.assertIn("# Context Diet Pack:", pack.rendered_output)
            self.assertIn("> Task: Add password reset", pack.rendered_output)
            self.assertIn("> Signals:", pack.rendered_output)
            self.assertGreater(pack.manifest.files_omitted_count, 0)
            self.assertTrue(
                all(o.omission_reason == "exceeds_token_budget" for o in pack.manifest.omitted)
            )

            explained = explain_selection(
                root,
                task="Add password reset",
                paths=["accounts/password_reset.py"],
                use_cache=False,
            )
            self.assertEqual(len(explained["selected"]), 1)
            self.assertEqual(explained["selected"][0]["path"], "accounts/password_reset.py")


class TestSecurityBoundaries(unittest.TestCase):
    """Tests for secret exclusion, binary/oversized guards, and path-traversal protection."""

    def test_sensitive_files_binary_and_oversized_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("APP_OK = 1\n", encoding="utf-8")
            (root / ".env").write_text("SECRET_KEY=supersecret\n", encoding="utf-8")
            (root / ".env.production").write_text("DB_PASS=secret\n", encoding="utf-8")
            (root / "private.key").write_text("PRIVATE KEY\n", encoding="utf-8")
            (root / "credentials.json").write_text('{"api_key": "x"}\n', encoding="utf-8")
            (root / "binary_like.py").write_text("A = 1\x00\x00\n", encoding="utf-8")
            (root / "huge.py").write_text("X = 1\n" * 300_000, encoding="utf-8")

            self.assertTrue(is_sensitive_filename(".env"))
            self.assertTrue(is_sensitive_filename(".env.local"))
            self.assertTrue(is_sensitive_filename("cert.pem"))
            self.assertFalse(is_sensitive_filename("auth_service.py"))

            pack, _, _, _, _, _ = build_context_pack(
                root,
                respect_gitignore=False,
                use_cache=False,
            )
            self.assertIn("APP_OK = 1", pack.rendered_output)
            self.assertNotIn("supersecret", pack.rendered_output)
            self.assertNotIn("PRIVATE KEY", pack.rendered_output)
            self.assertNotIn("BinaryFile", "".join(r.skeleton for r in pack.selected_records))

            categories = {w.category for w in pack.warnings}
            self.assertIn("sensitive_file", categories)
            self.assertIn("oversized_file", categories)
            self.assertIn("parser_warning", categories)

    def test_symlink_and_traversal_containment(self) -> None:
        with tempfile.TemporaryDirectory() as outer_tmp:
            outer = Path(outer_tmp)
            secret_outside = outer / "outside.py"
            secret_outside.write_text("OUTSIDE_SECRET = 999\n", encoding="utf-8")

            repo = outer / "repo"
            repo.mkdir()
            (repo / "inside.py").write_text("INSIDE_OK = 1\n", encoding="utf-8")

            self.assertTrue(is_within_root(repo / "inside.py", repo.resolve()))
            self.assertFalse(is_within_root(secret_outside, repo.resolve()))

            escape_link = repo / "escape.py"
            try:
                escape_link.symlink_to(secret_outside)
            except OSError:
                # Windows without Developer Mode may disallow symlinks
                pass
            else:
                pack, _, _, _, _, _ = build_context_pack(repo, use_cache=False)
                self.assertIn("INSIDE_OK = 1", pack.rendered_output)
                self.assertNotIn("OUTSIDE_SECRET", pack.rendered_output)
                self.assertTrue(
                    any(w.category == "security_symlink" for w in pack.warnings)
                )

            # Traversal via --deps outside root must fail cleanly
            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "scripts" / "extract_skeleton.py"),
                    str(repo),
                    "--deps",
                    "../outside.py",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("not found", proc.stderr)


if __name__ == "__main__":
    unittest.main()
