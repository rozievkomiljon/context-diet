# MCP Server & Agent Integrations (`context-diet`)

Context Diet exposes a local-first **Model Context Protocol (MCP)** server over `stdio` transport, reusing the exact same deterministic core engine as the CLI.

## Installation

Core Context Diet requires **zero runtime dependencies**. To enable the MCP server adapter (compatible with `mcp 1.x` and `mcp 2.x`):

```bash
# Install from GitHub:
pip install "context-diet[mcp] @ git+https://github.com/rozievkomiljon/context-diet.git"

# Or after PyPI publication:
pip install "context-diet[mcp]"

# Or with uv:
uv tool install --with mcp git+https://github.com/rozievkomiljon/context-diet.git
```

Verify the MCP entrypoint:

```bash
context-diet-mcp
# or from a local checkout:
PYTHONPATH=src python -m context_diet.adapters.mcp_server
```

*(Note: A stdio MCP server waits for JSON-RPC messages on `stdin`; press `Ctrl+C` to exit a manual test, or connect it from an MCP client below.)*

---

## Exposed MCP Tools

| Tool | Purpose |
| :--- | :--- |
| `analyze_repository` | Returns a compact `--format tree` overview and versioned manifest for a repository. |
| `build_context_pack` | Builds a task-relevant context pack (`--task`) within a token estimate budget, including manifest explanations. |
| `get_symbol_context` | Slices the full implementation and `L{start}-L{end}` line range for a symbol or `Class.method`. |
| `get_dependencies` | Returns `depends_on` and BFS `imported_by` blast-radius depths for a file or the whole repo. |
| `get_change_impact` | Inspects Git-changed files and computes their reverse-dependency blast radius. |
| `explain_selection` | Returns the versioned manifest explaining why specific files were selected or omitted. |

All MCP tools run locally, never transmit source code or secrets over the network, and store incremental caches strictly in the OS temp directory (`local_cache=False`) so target repositories remain untouched.

---

## Client Configuration Examples

### 1. Claude Code (`.mcp.json` or CLI)

```bash
claude mcp add context-diet -- context-diet-mcp
```

Or add to project `.mcp.json`:

```json
{
  "mcpServers": {
    "context-diet": {
      "command": "context-diet-mcp",
      "args": []
    }
  }
}
```

### 2. Cursor (`.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "context-diet": {
      "command": "context-diet-mcp",
      "args": []
    }
  }
}
```

### 3. Codex CLI (`~/.codex/config.toml`)

```toml
[mcp_servers.context-diet]
command = "context-diet-mcp"
args = []
enabled = true
```

### 4. OpenCode (`opencode.json`)

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "context-diet": {
        "type": "local",
        "command": ["context-diet-mcp"]
      }
    }
  }
}
```

### 5. Google Antigravity (Agent Skill + MCP)

**Option A — Agent Skill (`SKILL.md`, zero extra dependencies):**

```bash
git clone https://github.com/rozievkomiljon/context-diet.git .agent/skills/context-diet
```

**Option B — Antigravity MCP config (`mcp_config.json`):**

```json
{
  "mcpServers": {
    "context-diet": {
      "command": "context-diet-mcp",
      "args": []
    }
  }
}
```

---

## Troubleshooting

- **`Optional dependency 'mcp' is not installed`**: Install the MCP extra (`pip install "context-diet[mcp]"`). The core `context-diet` CLI and `scripts/extract_skeleton.py` continue working without `mcp`.
- **Running from source without installing globally**: Set `"command": "python3"`, `"args": ["-m", "context_diet.adapters.mcp_server"]`, and `"env": {"PYTHONPATH": "/path/to/context-diet/src"}`.
- **Large repositories**: Pass `max_tokens` (e.g. `6000`) and `lang` (e.g. `"py,ts"`) to `build_context_pack` or `analyze_repository` to stay within model context limits.
