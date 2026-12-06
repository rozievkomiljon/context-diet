# PROGRESS

## Maqsad
**Context Diet 2.0** (`rozievkomiljon/context-diet`) — AI kodlash agentlari uchun mahalliy, deterministik, nol yadroviy bog'liqlikka ega Context Intelligence Platform (CLI, Agent Skill va ixtiyoriy MCP server).

## Bajarildi
- **Phase 1 — Audit, Identity & Foundation (`523c609`)**:
  - `docs/audit.md` yaratildi.
  - `context_diet` / `context-diet` kanonik identifikatsiyasi joriy etildi (`src/context_diet/`, `pyproject.toml`, `SKILL.md`, CI), `hydrogen` esa eskirgan moslik (deprecation) aliasi sifatida saqlandi.
- **Phase 2 — Context Intelligence Core (`c83fe4a`)**:
  - `src/context_diet/core/` modullashtirildi (`parsers/python.py`, `parsers/typescript.py`, `parsers/rust.py`, `scanner.py`, `symbols.py`, `dependencies.py`, `ranking.py`, `budget.py`, `manifest.py`, `pack.py`, `models.py`).
  - `--task` vazifaga mos kontekst tanlash, tushuntiriladigan `RankSignal` reytingi, bog'liq fayllar/testlarni kengaytirish, versiyalangan `Manifest` (`2.0`) va xavfsizlik chegaralari (symlink, maxfiy fayllar, binary/katta fayllar) qo'shildi.
- **Phase 3 — MCP Server & Agent Integrations (`20d8bef`)**:
  - Ixtiyoriy `stdio` MCP adapter (`src/context_diet/adapters/mcp_server.py`, `pip install "context-diet[mcp]"`) va 6 ta MCP vositasi (`analyze_repository`, `build_context_pack`, `get_symbol_context`, `get_dependencies`, `get_change_impact`, `explain_selection`).
  - `docs/mcp.md`, yangilangan `SKILL.md` va `tests/test_v2_mcp.py`.
- **Phase 4 — Benchmarks, Documentation, CI & PR (`2ef3bf4`)**:
  - `benchmarks/fixtures/` (Django, Next.js, Tauri), `benchmarks/run_benchmarks.py`, `examples/demo.py`.
  - To'liq `README.md`, `docs/architecture.md`, `docs/benchmarks.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SECURITY.md`, GitHub issue shablonlari va yangilangan CI.
- **PR Release Readiness Fix**:
  - `pyproject.toml` (`setuptools>=68.0`, `wheel`) va `.github/workflows/ci.yml` PEP 517 izolyatsiyalangan wheel yig'ish, toza `venv` o'rnatish hamda alohida `mcp-integration` CI job'iga yangilandi.
  - `mcp_server.py` `mcp 2.x` (`MCPServer`) va `mcp 1.x` (`FastMCP`) SDK'lari bilan moslashtirildi; haqiqiy `stdio` MCP SDK integratsion testi qo'shildi (`tests/test_v2_mcp.py`).
  - `--local-cache` standart fayli `.context_diet_cache.json` ga o'tkazildi, mavjud `.hydrogen_cache.json` fayllarni o'zgartirmasdan read-only fallback qo'llab-quvvatlandi.

## Jarayonda
- To'liq lokal tekshiruvlar va GitHub Actions CI yashil holatga o'tishini tasdiqlash.

## Keyingi qadamlar
- PR ko'rib chiqilishi (`feat/context-diet-2-platform` -> `main`).
- Ma'qullangandan so'ng Go/SQL parserlari va reliz chop etishni ko'rib chiqish.

## Muhim qarorlar
- Yadroviy dvigatel (`src/context_diet/core/`) 100% Python 3.10+ standart kutubxonasida saqlandi; `mcp` esa ixtiyoriy extra (`[mcp]`) ga ajratildi.
- `len(text) // 4` hisoblash usuli barcha hujjatlar va manifestlarda aniq *taxminiy baholash* (`chars_div_4`) sifatida ko'rsatildi.
