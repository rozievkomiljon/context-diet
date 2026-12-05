# PROGRESS

## Maqsad
**Hydrogen** (`rozievkomiljon/context-diet`) — Python 3.10+ standart kutubxonasiga asoslangan, nol tashqi bog'liqlikka ega AST va strukturaviy skelet ajratuvchi CLI hamda universal AI Agent Skill (`SKILL.md`) tizimi.

## Bajarildi
- **v1.0.0 (Phase 1–5)** (`7447768`, teg `v1.0.0`):
  - Python AST, TS/JS va Rust (`.rs`) skelet skanerlari, framework teglari (Django, DRF, FastAPI, Next.js App Router, Tauri), `.gitignore` parseri, `score_file`, `--focus`, `--max-tokens`, inkremental SHA-256 kesh, `markdown`/`json`/`tree` formatlari, `src/hydrogen/` paketi, `pyproject.toml`, MIT `LICENSE` va GitHub Actions CI.
- **v2.0.0 — Part A**:
  - **Jarrohlik simbol kesimi (`--symbol <name>`)**: Python AST (`decorator_list` bilan aniq `lineno`..`end_lineno`) hamda TS/JS va Rust qavs chuqurligiga asoslangan qator oralig'i (`L{start}-L{end}`) kesimi (`Class.method` va oddiy simbollar, `markdown` va `json` formatlarida).
  - **Import va portlash-radiusi grafi (`--deps [target_path]`)**: Python (`import`, `from ... import`, nisbiy `.`/`..`), TS/JS (`import ... from`, `require`, `@/` aliaslar) va Rust (`mod`, `use crate::...`) uchun to'g'ridan-to'g'ri bog'liqliklar (`depends_on`) va BFS transzitiv teskari bog'liqliklar (`imported_by` chuqurlik darajalari bilan).
  - **Git-xabardor kontekst (`--changed`)**: `git status --porcelain -uall` (yoki toza ishchi daraxtda `HEAD` dagi o'zgarishlar) orqali o'zgargan fayllarga `+2000` (`[Git Changed]`) va ularning 1-pog'ona teskari bog'liqliklariga `+800` (`[Changed Dependent]`) ustuvorlik berish; Git'dan tashqarida ogohlantirish bilan xatosiz davom etish.
  - `tests/test_v2_part_a.py` qo'shildi va barcha 30 ta test (Phases 1–5 + v2 Part A) muvaffaqiyatli o'tdi.

## Jarayonda
- `v2.0.0` Part A o'zgarishlarini commit va `origin main` ga push qilish.

## Keyingi qadamlar
- `v2.0.0` Part B (masalan, qo'shimcha tillar, hujjatlar yangilanishi va `v2.0.0` relizi).

## Muhim qarorlar
- `PARSER_VERSION` `"5"` ga oshirildi va kesh yozuvlariga `raw_imports` qo'shildi, shu sababli `--deps` va `--changed` ham kesh hitlaridan foydalanadi.
- v1.0.0 paketlash testlari bilan to'liq moslik uchun `VERSION = "1.0.0"` saqlab qolindi (`v2.0.0` Part B da yakuniy versiya ko'tariladi).
