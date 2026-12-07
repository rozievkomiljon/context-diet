"""Phase 4 unit tests: incremental hash cache and markdown/json/tree output formats."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import extract_skeleton  # noqa: E402


class TestIncrementalCache(unittest.TestCase):
    """Tests for temp cache, --local-cache, --no-cache, and invalidation."""

    def test_default_temp_cache_hit_and_clean_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "models.py").write_text("class User:\n    id: int\n", encoding="utf-8")
            (root / "views.py").write_text("def index() -> None:\n    pass\n", encoding="utf-8")

            script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"
            cache_file = extract_skeleton._resolve_cache_path(root, local_cache=False)
            if cache_file.exists():
                cache_file.unlink()

            # First run: cold cache (0 hits, 2 misses)
            first = subprocess.run(
                [sys.executable, str(script_path), str(root), "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(first.returncode, 0, msg=first.stderr)
            self.assertIn("Cache: 0 hits, 2 misses", first.stderr)
            # Default cache must NOT pollute the target repository
            self.assertFalse((root / ".context_diet_cache.json").exists())
            self.assertFalse((root / ".hydrogen_cache.json").exists())
            self.assertTrue(cache_file.exists())

            # Second run: warm cache (2 hits, 0 misses)
            second = subprocess.run(
                [sys.executable, str(script_path), str(root), "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(second.returncode, 0, msg=second.stderr)
            self.assertIn("Cache: 2 hits, 0 misses", second.stderr)
            self.assertEqual(first.stdout, second.stdout)

            # Touch mtime without changing content -> SHA-256 verification still yields cache hit
            models_path = root / "models.py"
            st = models_path.stat()
            os.utime(models_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            touched = subprocess.run(
                [sys.executable, str(script_path), str(root), "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(touched.returncode, 0, msg=touched.stderr)
            self.assertIn("Cache: 2 hits, 0 misses", touched.stderr)

            # Cleanup temp cache entry
            if cache_file.exists():
                cache_file.unlink()

    def test_local_cache_invalidation_and_nocache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models_path = root / "models.py"
            views_path = root / "views.py"
            models_path.write_text("class Item:\n    id: int\n", encoding="utf-8")
            views_path.write_text("def list_items() -> list[int]:\n    return []\n", encoding="utf-8")

            script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"

            # Run 1 with --local-cache
            r1 = subprocess.run(
                [sys.executable, str(script_path), str(root), "--local-cache", "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r1.returncode, 0, msg=r1.stderr)
            self.assertIn("Cache: 0 hits, 2 misses", r1.stderr)
            local_cache = root / ".context_diet_cache.json"
            self.assertTrue(local_cache.is_file())
            self.assertFalse((root / ".hydrogen_cache.json").exists())
            self.assertNotIn(".context_diet_cache.json", r1.stdout)

            # Run 2 with --local-cache: 2 hits
            r2 = subprocess.run(
                [sys.executable, str(script_path), str(root), "--local-cache", "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r2.returncode, 0, msg=r2.stderr)
            self.assertIn("Cache: 2 hits, 0 misses", r2.stderr)

            # Modify models.py -> 1 hit (views.py), 1 miss (models.py) and updated skeleton
            models_path.write_text(
                "class Item:\n    id: int\n    title: str\n",
                encoding="utf-8",
            )
            r3 = subprocess.run(
                [sys.executable, str(script_path), str(root), "--local-cache", "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r3.returncode, 0, msg=r3.stderr)
            self.assertIn("Cache: 1 hits, 1 misses", r3.stderr)
            self.assertIn("title: str", r3.stdout)

            # --no-cache bypasses cache reads and writes
            r4 = subprocess.run(
                [sys.executable, str(script_path), str(root), "--local-cache", "--no-cache", "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r4.returncode, 0, msg=r4.stderr)
            self.assertIn("Cache: 0 hits, 2 misses", r4.stderr)

    def test_legacy_hydrogen_local_cache_preserved_and_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models_path = root / "models.py"
            models_path.write_text("class Legacy:\n    id: int\n", encoding="utf-8")

            legacy_payload = '{"version":"5","entries":{"models.py":{"skeleton_lines":["class Legacy:","    id: int"],"tags":[],"raw_imports":[],"symbol_locations":[{"name":"Legacy","start_line":1,"end_line":2}],"raw_size":23,"raw_chars":23,"mtime_ns":0,"sha256":"legacy","error_comment":null}}}'
            legacy_file = root / ".hydrogen_cache.json"
            legacy_file.write_text(legacy_payload, encoding="utf-8")

            script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"
            proc = subprocess.run(
                [sys.executable, str(script_path), str(root), "--local-cache", "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(legacy_file.is_file())
            self.assertEqual(legacy_file.read_text(encoding="utf-8"), legacy_payload)
            self.assertTrue((root / ".context_diet_cache.json").is_file())
            self.assertNotIn(".hydrogen_cache.json", proc.stdout)
            self.assertNotIn(".context_diet_cache.json", proc.stdout)


class TestMultiFormatOutput(unittest.TestCase):
    """Tests for --format json and --format tree outputs."""

    def test_json_format_valid_with_max_tokens_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "core").mkdir()
            (root / "core" / "models.py").write_text(
                "from django.db import models\n\n"
                "class Session(models.Model):\n"
                "    code = models.CharField(max_length=32)\n",
                encoding="utf-8",
            )
            (root / "services").mkdir()
            for idx in range(4):
                body = "\n".join(
                    f"def compute_metric_{idx}_{j}(value: float) -> float:\n    return value\n"
                    for j in range(5)
                )
                (root / "services" / f"svc_{idx}.py").write_text(body, encoding="utf-8")

            script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script_path),
                    str(root),
                    "--format",
                    "json",
                    "--max-tokens",
                    "220",
                    "--no-cache",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

            parsed = json.loads(proc.stdout)
            self.assertIn("meta", parsed)
            self.assertIn("files", parsed)
            self.assertIn("omitted", parsed)

            meta = parsed["meta"]
            self.assertEqual(meta["format"], "json")
            self.assertEqual(meta["files_included"], len(parsed["files"]))
            self.assertGreaterEqual(meta["files_included"], 1)
            self.assertGreater(meta["files_omitted"], 0)
            self.assertEqual(meta["files_omitted"], parsed["omitted"]["files_count"])
            self.assertEqual(meta["cache_hits"], 0)
            self.assertEqual(meta["cache_misses"], 5)

            top_file = parsed["files"][0]
            self.assertEqual(top_file["path"], "core/models.py")
            self.assertEqual(top_file["language"], "python")
            self.assertIn("[Django Models]", top_file["tags"])
            self.assertIn("class Session(models.Model):", top_file["skeleton"])
            self.assertGreater(len(parsed["omitted"]["top_directories"]), 0)

    def test_tree_format_compact_outline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "models.py").write_text(
                "from django.db import models\n\n"
                "class TestSession(models.Model):\n"
                "    score: float\n\n"
                "def compute_band(raw: int) -> float:\n"
                "    return float(raw)\n",
                encoding="utf-8",
            )
            (root / "client.ts").write_text(
                "export interface AuthState { ok: boolean }\n"
                "export async function login(user: string): Promise<AuthState> {\n"
                "  return { ok: true };\n"
                "}\n",
                encoding="utf-8",
            )
            (root / "commands.rs").write_text(
                "#[tauri::command]\n"
                "pub async fn get_status() -> Result<String, String> {\n"
                "    Ok(String::new())\n"
                "}\n",
                encoding="utf-8",
            )

            script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"
            proc = subprocess.run(
                [sys.executable, str(script_path), str(root), "--format", "tree", "--no-cache"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

            lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("`")]
            self.assertEqual(len(lines), 3)
            self.assertTrue(
                any(
                    "`models.py` [Django Models] -> class TestSession(models.Model), def compute_band(raw: int) -> float"
                    in ln
                    for ln in lines
                )
            )
            self.assertTrue(
                any(
                    "`commands.rs` [Tauri Commands] -> pub async fn get_status() -> Result<String, String>"
                    in ln
                    for ln in lines
                )
            )
            self.assertTrue(
                any(
                    "`client.ts` -> export interface AuthState, export async function login(user: string): Promise<AuthState>"
                    in ln
                    for ln in lines
                )
            )


if __name__ == "__main__":
    unittest.main()
