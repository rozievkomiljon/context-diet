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
- **Phase 4 — Benchmarks, Documentation, CI & PR**:
  - `benchmarks/fixtures/` (Django, Next.js, Tauri), `benchmarks/run_benchmarks.py`, `examples/demo.py`.
  - To'liq `README.md`, `docs/architecture.md`, `docs/benchmarks.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SECURITY.md`, GitHub issue shablonlari va yangilangan CI.

## Jarayonda
- Yakuniy to'liq testlar, paket yig'ish tekshiruvi, feature branch'ni push qilish va `main` ga PR ochish (merge qilmasdan).

## Keyingi qadamlar
- PR ko'rib chiqilishi (`feat/context-diet-2-platform` -> `main`).
- Ma'qullangandan so'ng Go/SQL parserlari va reliz chop etishni ko'rib chiqish.

## Muhim qarorlar
- Yadroviy dvigatel (`src/context_diet/core/`) 100% Python 3.10+ standart kutubxonasida saqlandi; `mcp` esa ixtiyoriy extra (`[mcp]`) ga ajratildi.
- `len(text) // 4` hisoblash usuli barcha hujjatlar va manifestlarda aniq *taxminiy baholash* (`chars_div_4`) sifatida ko'rsatildi.
