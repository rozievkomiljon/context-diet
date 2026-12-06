"""Phase 3 integration tests: MCP adapter tools, validation, optional dependency, and safety."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REQUIRES_LIVE_MCP = os.environ.get("CONTEXT_DIET_REQUIRE_MCP") == "1"
HAS_MCP_SDK = importlib.util.find_spec("mcp") is not None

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


def _extract_mcp_text(result: object) -> str:
    content = getattr(result, "content", None) or []
    parts = [getattr(item, "text", "") for item in content if getattr(item, "text", None)]
    return "\n".join(parts)


class TestRealMCPSDKIntegration(unittest.TestCase):
    """End-to-end stdio integration tests using the actual installed MCP Python SDK."""

    def _resolve_mcp_server_command(self) -> list[str]:
        scripts_dir = Path(sys.executable).parent
        exe_names = ["context-diet-mcp.exe", "context-diet-mcp"] if os.name == "nt" else ["context-diet-mcp"]
        for name in exe_names:
            candidate = scripts_dir / name
            if candidate.is_file():
                return [str(candidate)]
        on_path = shutil.which("context-diet-mcp")
        if on_path:
            return [on_path]
        return []

    def test_real_mcp_stdio_session_all_tools_and_errors(self) -> None:
        if not HAS_MCP_SDK:
            if REQUIRES_LIVE_MCP:
                self.fail("CONTEXT_DIET_REQUIRE_MCP=1 is set, but 'mcp' SDK is not installed.")
            self.skipTest("Optional 'mcp' SDK not installed; install context-diet[mcp] to run live MCP stdio tests.")

        server_cmd = self._resolve_mcp_server_command()
        if not server_cmd:
            self.fail(
                "MCP SDK is installed but 'context-diet-mcp' console script was not found. "
                "Install the package in this environment with `pip install .[mcp]`."
            )

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def _exercise_session(repo_root: Path) -> None:
            server_params = StdioServerParameters(
                command=server_cmd[0],
                args=server_cmd[1:],
                cwd=str(REPO_ROOT),
            )
            async with stdio_client(server_params) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    init_result = await session.initialize()
                    server_info = getattr(init_result, "server_info", None) or getattr(
                        init_result, "serverInfo", None
                    )
                    self.assertIsNotNone(server_info)
                    self.assertEqual(server_info.name, "context-diet")

                    listed = await session.list_tools()
                    discovered_names = {tool.name for tool in listed.tools}
                    expected_tools = {
                        "analyze_repository",
                        "build_context_pack",
                        "get_symbol_context",
                        "get_dependencies",
                        "get_change_impact",
                        "explain_selection",
                    }
                    self.assertEqual(discovered_names, expected_tools)

                    # 1. analyze_repository
                    r_repo = await session.call_tool("analyze_repository", {"path": str(repo_root)})
                    self.assertFalse(r_repo.is_error)
                    repo_payload = json.loads(_extract_mcp_text(r_repo))
                    self.assertTrue(repo_payload["ok"])
                    self.assertIn("core/auth.py", repo_payload["overview_tree"])
                    self.assertEqual(repo_payload["manifest"]["schema_version"], "2.0")

                    # 2. build_context_pack
                    r_pack = await session.call_tool(
                        "build_context_pack",
                        {
                            "path": str(repo_root),
                            "task": "Fix password verification bug",
                            "max_tokens": 5000,
                        },
                    )
                    self.assertFalse(r_pack.is_error)
                    pack_payload = json.loads(_extract_mcp_text(r_pack))
                    self.assertEqual(pack_payload["meta"]["task"], "Fix password verification bug")
                    self.assertEqual(pack_payload["files"][0]["path"], "core/auth.py")

                    # 3. get_symbol_context
                    r_sym = await session.call_tool(
                        "get_symbol_context",
                        {"path": str(repo_root), "symbol": "AuthManager.verify_password"},
                    )
                    self.assertFalse(r_sym.is_error)
                    sym_payload = json.loads(_extract_mcp_text(r_sym))
                    self.assertTrue(sym_payload["ok"])
                    self.assertEqual(sym_payload["matches_count"], 1)
                    self.assertIn("return len(raw) >= 8", sym_payload["matches"][0]["code"])

                    # 4. get_dependencies
                    r_dep = await session.call_tool(
                        "get_dependencies",
                        {"path": str(repo_root), "target_file": "core/auth.py"},
                    )
                    self.assertFalse(r_dep.is_error)
                    dep_payload = json.loads(_extract_mcp_text(r_dep))
                    self.assertTrue(dep_payload["ok"])
                    self.assertEqual(dep_payload["imported_by"], [{"path": "api.py", "depth": 1}])

                    # 5. get_change_impact
                    r_chg = await session.call_tool("get_change_impact", {"path": str(repo_root)})
                    self.assertFalse(r_chg.is_error)
                    chg_payload = json.loads(_extract_mcp_text(r_chg))
                    self.assertTrue(chg_payload["ok"])
                    self.assertEqual(chg_payload["changed_files"], [])
                    self.assertIsNotNone(chg_payload["warning"])

                    # 6. explain_selection
                    r_exp = await session.call_tool(
                        "explain_selection",
                        {
                            "path": str(repo_root),
                            "task": "Fix password verification bug",
                            "paths": ["core/auth.py"],
                        },
                    )
                    self.assertFalse(r_exp.is_error)
                    exp_payload = json.loads(_extract_mcp_text(r_exp))
                    self.assertTrue(exp_payload["ok"])
                    self.assertEqual(exp_payload["manifest"]["selected"][0]["path"], "core/auth.py")

                    # Invalid inputs and error handling
                    bad_repo = await session.call_tool(
                        "analyze_repository", {"path": str(repo_root / "missing_dir_xyz")}
                    )
                    bad_repo_payload = json.loads(_extract_mcp_text(bad_repo))
                    self.assertFalse(bad_repo_payload["ok"])
                    self.assertIn("does not exist", bad_repo_payload["error"])

                    bad_task = await session.call_tool(
                        "build_context_pack", {"path": str(repo_root), "task": "   "}
                    )
                    bad_task_payload = json.loads(_extract_mcp_text(bad_task))
                    self.assertFalse(bad_task_payload["ok"])

                    bad_sym = await session.call_tool(
                        "get_symbol_context", {"path": str(repo_root), "symbol": "NoSuchSymbolXYZ"}
                    )
                    bad_sym_payload = json.loads(_extract_mcp_text(bad_sym))
                    self.assertFalse(bad_sym_payload["ok"])

                    bad_dep = await session.call_tool(
                        "get_dependencies", {"path": str(repo_root), "target_file": "missing_file.py"}
                    )
                    bad_dep_payload = json.loads(_extract_mcp_text(bad_dep))
                    self.assertFalse(bad_dep_payload["ok"])

        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            TestMCPAdapterIntegration()._create_sample_repo(repo_root)
            before_files = sorted(p.relative_to(repo_root).as_posix() for p in repo_root.rglob("*"))

            asyncio.run(_exercise_session(repo_root))

            after_files = sorted(p.relative_to(repo_root).as_posix() for p in repo_root.rglob("*"))
            self.assertEqual(before_files, after_files)

        # CLI continues to work normally with MCP installed too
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
