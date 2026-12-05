"""Phase 3 integration tests: MCP adapter tools, validation, optional dependency, and safety."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"

sys.path.insert(0, str(SRC_DIR))

from context_diet.adapters import mcp_server  # noqa: E402


class _FakeFastMCP:
    """Minimal FastMCP stand-in for testing tool registration without external mcp SDK."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.tools: dict[str, object] = {}
        self.transport: str | None = None

    def tool(self, name: str | None = None):
        def decorator(fn):
            self.tools[name or fn.__name__] = fn
            return fn

        return decorator

    def run(self, transport: str = "stdio") -> None:
        self.transport = transport


class TestMCPAdapterIntegration(unittest.TestCase):
    """Tests for MCP tool discovery, execution, error handling, and safety."""

    def _create_sample_repo(self, root: Path) -> None:
        (root / "core").mkdir()
        (root / "core" / "__init__.py").write_text("", encoding="utf-8")
        (root / "core" / "auth.py").write_text(
            "class AuthManager:\n"
            "    def verify_password(self, raw: str) -> bool:\n"
            "        return len(raw) >= 8\n",
            encoding="utf-8",
        )
        (root / "api.py").write_text(
            "from core.auth import AuthManager\n\n"
            "def login_endpoint(pw: str) -> bool:\n"
            "    return AuthManager().verify_password(pw)\n",
            encoding="utf-8",
        )

    def test_mcp_tool_discovery_and_execution_and_zero_repo_writes(self) -> None:
        server = mcp_server.create_mcp_server(server_factory=_FakeFastMCP)
        self.assertEqual(server.name, "context-diet")
        expected_tools = {
            "analyze_repository",
            "build_context_pack",
            "get_symbol_context",
            "get_dependencies",
            "get_change_impact",
            "explain_selection",
        }
        self.assertEqual(set(server.tools.keys()), expected_tools)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_sample_repo(root)
            before_files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))

            # 1. analyze_repository
            repo_res = json.loads(mcp_server.analyze_repository(path=str(root)))
            self.assertTrue(repo_res["ok"])
            self.assertIn("core/auth.py", repo_res["overview_tree"])
            self.assertEqual(repo_res["manifest"]["schema_version"], "2.0")

            # 2. build_context_pack
            pack_res = json.loads(
                mcp_server.build_context_pack_tool(
                    path=str(root),
                    task="Fix password verification bug",
                    max_tokens=5000,
                )
            )
            self.assertEqual(pack_res["meta"]["task"], "Fix password verification bug")
            self.assertIn("manifest", pack_res)
            self.assertEqual(pack_res["files"][0]["path"], "core/auth.py")

            # 3. get_symbol_context
            sym_res = json.loads(
                mcp_server.get_symbol_context(
                    path=str(root),
                    symbol="AuthManager.verify_password",
                )
            )
            self.assertTrue(sym_res["ok"])
            self.assertEqual(sym_res["matches_count"], 1)
            self.assertIn("return len(raw) >= 8", sym_res["matches"][0]["code"])

            # 4. get_dependencies
            dep_res = json.loads(
                mcp_server.get_dependencies(path=str(root), target_file="core/auth.py")
            )
            self.assertTrue(dep_res["ok"])
            self.assertEqual(dep_res["imported_by"], [{"path": "api.py", "depth": 1}])

            # 5. get_change_impact (non-git temp dir warns gracefully)
            chg_res = json.loads(mcp_server.get_change_impact(path=str(root)))
            self.assertTrue(chg_res["ok"])
            self.assertEqual(chg_res["changed_files"], [])
            self.assertIsNotNone(chg_res["warning"])

            # 6. explain_selection
            exp_res = json.loads(
                mcp_server.explain_selection_tool(
                    path=str(root),
                    task="Fix password verification bug",
                    paths=["core/auth.py"],
                )
            )
            self.assertTrue(exp_res["ok"])
            self.assertEqual(exp_res["manifest"]["selected"][0]["path"], "core/auth.py")

            # Verify zero files written inside target repository
            after_files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
            self.assertEqual(before_files, after_files)

    def test_input_validation_large_limits_and_missing_mcp_fallback(self) -> None:
        # Invalid paths & empty params return structured error JSON
        err_missing = json.loads(mcp_server.analyze_repository(path="nonexistent_dir_xyz"))
        self.assertFalse(err_missing["ok"])
        self.assertIn("does not exist", err_missing["error"])

        err_empty_task = json.loads(mcp_server.build_context_pack_tool(path=".", task="   "))
        self.assertFalse(err_empty_task["ok"])

        err_missing_sym = json.loads(mcp_server.get_symbol_context(path=".", symbol="NoSuchSymXYZ"))
        self.assertFalse(err_missing_sym["ok"])

        # Large input clamping does not fail
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_sample_repo(root)
            huge_limit = json.loads(
                mcp_server.analyze_repository(
                    path=str(root),
                    max_files=999_999,
                    max_tokens=9_999_999,
                )
            )
            self.assertTrue(huge_limit["ok"])
            self.assertEqual(huge_limit["manifest"]["budget"]["max_tokens"], mcp_server.MAX_ALLOWED_TOKENS)

        # Missing optional mcp dependency produces clear error and non-zero exit without breaking CLI
        with mock.patch.object(mcp_server, "FastMCP", None):
            with self.assertRaises(RuntimeError) as ctx:
                mcp_server.create_mcp_server()
            self.assertIn("context-diet[mcp]", str(ctx.exception))
            self.assertEqual(mcp_server.main(), 1)

        # Core CLI still works cleanly without mcp installed
        cli_proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "extract_skeleton.py"), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cli_proc.returncode, 0)
        self.assertEqual(cli_proc.stdout.strip(), "context-diet 2.0.0")


if __name__ == "__main__":
    unittest.main()
