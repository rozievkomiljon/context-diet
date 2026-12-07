"""Comprehensive Phase 1 unit tests for Context Diet skeleton extractor."""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import extract_skeleton  # noqa: E402


class TestPythonExtraction(unittest.TestCase):
    """Tests for Python AST skeleton extraction."""

    def test_constants_all_and_truncation(self) -> None:
        source = (
            '__all__ = ["UserService", "MAX_RETRIES"]\n'
            "MAX_RETRIES = 5\n"
            "LONG_PAYLOAD = " + repr("x" * 120) + "\n"
            "local_helper = 'should_not_appear'\n"
        )
        out = extract_skeleton.extract_python_skeleton(source)
        self.assertIn("__all__ = ['UserService', 'MAX_RETRIES']", out)
        self.assertIn("MAX_RETRIES = 5", out)
        self.assertIn("LONG_PAYLOAD = ", out)
        self.assertIn("...", out)
        self.assertNotIn("local_helper", out)
        for line in out.splitlines():
            if line.startswith("LONG_PAYLOAD = "):
                val_part = line.split(" = ", 1)[1]
                self.assertLessEqual(len(val_part), extract_skeleton.MAX_PREVIEW_LEN)

    def test_nested_classes_async_decorators_and_docstrings(self) -> None:
        source = '''
from dataclasses import dataclass

@dataclass
class Outer(BaseModel):
    """Outer model summary.

    Detailed second paragraph that must be stripped.
    """
    score: float
    status = models.CharField(max_length=32, default="pending", choices=["a", "b", "c", "d"])

    class Meta:
        """Nested metadata class."""
        ordering = ["-created_at"]

    @property
    def label(self) -> str:
        """Return display label."""
        secret_impl = "do_not_include_body"
        return f"{self.status}:{secret_impl}"

    @staticmethod
    def ping() -> bool:
        return True

    @router.get("/items/{item_id}")
    async def fetch_item(
        self,
        item_id: int,
        /,
        mode: str = "fast",
        *args: str,
        strict: bool = True,
        **kwargs: object,
    ) -> dict[str, object]:
        """Fetch an item asynchronously.

        Body details omitted.
        """
        internal_query = "SELECT * FROM items"
        return {"id": item_id, "q": internal_query}
'''
        out = extract_skeleton.extract_python_skeleton(source)

        self.assertIn("@dataclass", out)
        self.assertIn("class Outer(BaseModel):", out)
        self.assertIn('    """Outer model summary."""', out)
        self.assertNotIn("Detailed second paragraph", out)

        self.assertIn("    score: float", out)
        self.assertIn("    status = ", out)

        # Nested class
        self.assertIn("    class Meta:", out)
        self.assertIn('        """Nested metadata class."""', out)
        self.assertIn("        ordering = ['-created_at']", out)

        # Decorators and methods
        self.assertIn("    @property", out)
        self.assertIn("    def label(self) -> str:", out)
        self.assertIn('        """Return display label."""', out)
        self.assertNotIn("secret_impl", out)

        self.assertIn("    @staticmethod", out)
        self.assertIn("    def ping() -> bool: ...", out)

        self.assertIn("    @router.get('/items/{item_id}')", out)
        self.assertIn(
            "    async def fetch_item(self, item_id: int, /, mode: str = 'fast', "
            "*args: str, strict: bool = True, **kwargs: object) -> dict[str, object]:",
            out,
        )
        self.assertIn('        """Fetch an item asynchronously."""', out)
        self.assertNotIn("internal_query", out)

    def test_bare_kwonly_star_parameter(self) -> None:
        source = (
            "def configure(name: str, *, retries: int = 3, debug: bool) -> None:\n"
            "    x = name\n"
        )
        out = extract_skeleton.extract_python_skeleton(source)
        self.assertEqual(
            out.strip(),
            "def configure(name: str, *, retries: int = 3, debug: bool) -> None: ...",
        )


class TestTypeScriptJavaScriptExtraction(unittest.TestCase):
    """Tests for TS/JS structural skeleton extraction."""

    def test_multiline_interfaces_types_enums_and_classes(self) -> None:
        source = """
import { Logger } from './logger';

export interface UserProfile<T extends Record<string, unknown>> {
  id: string;
  meta: T;
  nested: {
    active: boolean;
    roles: string[];
  };
}

export type ApiResponse<T> =
  | { ok: true; data: T }
  | { ok: false; error: string };

export enum Role {
  Student = 'student',
  Teacher = 'teacher',
  Admin = 'admin',
}

export class AuthService<T extends Record<string, unknown>> {
  private readonly secret: string;
  onEvent: (payload: { id: string }) => void;

  constructor(secret: string) {
    this.secret = secret;
    console.log("init_body_should_strip");
  }

  async verify<U extends T>(token: string): Promise<U> {
    const decoded = token.split(".");
    return JSON.parse(decoded[1]) as U;
  }
}
"""
        out = extract_skeleton.extract_ts_js_skeleton(source)

        self.assertIn("export interface UserProfile<T extends Record<string, unknown>>", out)
        self.assertIn("roles: string[];", out)
        self.assertIn("export type ApiResponse<T> =", out)
        self.assertIn("export enum Role {", out)
        self.assertIn("export class AuthService<T extends Record<string, unknown>> {", out)
        self.assertIn("private readonly secret: string;", out)
        self.assertIn("onEvent: (payload: { id: string }) => void;", out)
        self.assertIn("constructor(secret: string) { /* ... */ }", out)
        self.assertIn("async verify<U extends T>(token: string): Promise<U> { /* ... */ }", out)

        # Implementation bodies stripped
        self.assertNotIn("init_body_should_strip", out)
        self.assertNotIn("JSON.parse", out)

    def test_generic_functions_object_return_and_arrow_functions(self) -> None:
        source = """
export async function fetchRecords<T extends Record<string, unknown>>(
  endpoint: string,
  options: { timeout: number } = { timeout: 5000 }
): Promise<T[]> {
  const res = await fetch(endpoint, options);
  return res.json();
}

export function getHealth(): { ok: boolean } {
  const status = true;
  return { ok: status };
}

export const transformUser: (raw: string) => User = (raw) => {
  const parsed = JSON.parse(raw);
  return parsed;
};

export const multiply = (a: number, b: number): number => a * b;
"""
        out = extract_skeleton.extract_ts_js_skeleton(source)

        self.assertIn(
            "export async function fetchRecords<T extends Record<string, unknown>>("
            " endpoint: string, options: { timeout: number } = { timeout: 5000 } ): Promise<T[]> { /* ... */ }",
            out,
        )
        self.assertIn("export function getHealth(): { ok: boolean } { /* ... */ }", out)
        self.assertIn("export const transformUser: (raw: string) => User = (raw) => { /* ... */ };", out)
        self.assertIn("export const multiply = (a: number, b: number): number => /* ... */;", out)

        # Bodies stripped
        self.assertNotIn("fetch(endpoint", out)
        self.assertNotIn("const status = true", out)
        self.assertNotIn("JSON.parse(raw)", out)
        self.assertNotIn("a * b", out)


class TestResilienceFilteringAndCLI(unittest.TestCase):
    """Tests for error isolation, directory filtering, POSIX paths, and CLI --stats."""

    def test_syntax_error_and_encoding_isolation_and_ignored_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Valid Python module in nested folder
            pkg = root / "app" / "services"
            pkg.mkdir(parents=True)
            (pkg / "valid.py").write_text(
                "MAX_ITEMS = 10\ndef run() -> None:\n    pass\n",
                encoding="utf-8",
            )

            # Broken Python file with SyntaxError
            (root / "broken.py").write_text(
                "def broken(:\n    pass\n",
                encoding="utf-8",
            )

            # Invalid UTF-8 file
            (root / "bad_bytes.py").write_bytes(b"\xff\xfe\x00\x81")

            # Ignored directories
            for ignored in ("node_modules", ".venv", "__pycache__", ".git", "migrations", ".hidden"):
                d = root / ignored
                d.mkdir(parents=True)
                (d / "ignored_file.py").write_text("SHOULD_NOT_APPEAR = 1\n", encoding="utf-8")

            out_buf = io.StringIO()
            err_buf = io.StringIO()
            files, raw_chars, diet_chars = extract_skeleton.run_extraction(
                root,
                max_files=150,
                out=out_buf,
                err=err_buf,
                show_stats=True,
            )

            stdout = out_buf.getvalue()
            stderr = err_buf.getvalue()

            self.assertEqual(files, 3)
            self.assertGreater(raw_chars, 0)
            self.assertGreater(diet_chars, 0)

            # Cross-platform POSIX path normalization
            self.assertIn("## `app/services/valid.py`", stdout)
            self.assertNotIn("\\", stdout.split("```")[0])

            # Error isolation comments present and valid file still processed
            self.assertIn("## `broken.py`", stdout)
            self.assertIn("SyntaxError", stdout)
            self.assertIn("## `bad_bytes.py`", stdout)
            self.assertIn("UnicodeDecodeError", stdout)
            self.assertIn("MAX_ITEMS = 10", stdout)

            # Ignored dirs never leaked
            self.assertNotIn("SHOULD_NOT_APPEAR", stdout)
            self.assertNotIn("ignored_file.py", stdout)

            # --stats format verification on stderr, stdout stays pure Markdown
            self.assertIn("Files: 3", stderr)
            self.assertIn(f"Raw tokens: {raw_chars // 4}", stderr)
            self.assertIn(f"Diet tokens: {diet_chars // 4}", stderr)
            self.assertIn("Saved:", stderr)
            self.assertIn("%", stderr)
            self.assertNotIn("[Hydrogen]", stdout)
            self.assertNotIn("[Context Diet]", stdout)

    def test_max_files_limit_and_cli_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx in range(5):
                (root / f"mod_{idx}.py").write_text(f"CONST_{idx} = {idx}\n", encoding="utf-8")

            script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"
            proc = subprocess.run(
                [sys.executable, str(script_path), str(root), "--max-files", "2", "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("Files: 2", proc.stderr)
            self.assertIn("CONST_0 = 0", proc.stdout)
            self.assertIn("CONST_1 = 1", proc.stdout)
            self.assertNotIn("CONST_2 = 2", proc.stdout)


if __name__ == "__main__":
    unittest.main()
