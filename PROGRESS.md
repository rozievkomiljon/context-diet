# PROGRESS

## Maqsad
**Hydrogen** (`rozievkomiljon/context-diet`) — Python 3.10+ standart kutubxonasiga asoslangan, nol tashqi bog'liqlikka ega AST va strukturaviy skelet ajratuvchi CLI hamda universal AI Agent Skill (`SKILL.md`) tizimini yaratish.

## Bajarildi
- **Phase 1 (`38d23be`)**:
  - Git ombori (`main`), `.gitignore`, Python AST ajratuvchi, TS/JS leksik ajratuvchi, past xotira oqimi, xato izolyatsiyasi, `--max-files` / `--stats`, `SKILL.md`, `README.md` va `tests/test_phase1_core.py` yakunlandi.
- **Phase 2 (`40ecaba`)**:
  - Rust (`.rs`) skelet ajratuvchi, Django/DRF/FastAPI/Next.js/Tauri framework teglari, Django `urlpatterns` ajratuvchisi, `--lang` CLI filtri va `tests/test_phase2_frameworks.py` yakunlandi.
- **Phase 3 (Smart Ranking, `.gitignore` Support, and Token Budget Enforcement)**:
  - **`.gitignore` parser (`GitIgnoreMatcher`)**: ildiz va ichki kataloglardagi `.gitignore` fayllarini yuklaydi; `#` izohlari, bo'sh qatorlar, `/` katalog qoidalari, `*.log` / `**` wildcards, `/root_only` bog'langan qoidalar va `!` inkor qoidalarini qo'llab-quvvatlaydi; `--no-gitignore` bayrog'i qo'shildi.
  - **Arxitekturaviy muhimlik reytingi (`score_file`)**:
    - Tier 1 (`300`): modellar, sxemalar, serializerlar, URL/API marshrutlari, kirish nuqtalari (`main.*`, `manage.py`, `lib.rs`) va konfiguratsiya (`settings.*`, `config.*`).
    - Tier 2 (`200–220`): servislar, viewlar, kontrollerlar, middleware, hooklar, storelar, sahifa/layoutlar.
    - Tier 3 (`80–100`): testlar (`test_*.py`, `*.spec.ts`, `*.test.tsx`), fixturelar, seedlar, skriptlar.
    - Bir xil ballar `rel_path` bo'yicha deterministik tartiblanadi.
  - **Token byudjeti va fokus (`--max-tokens`, `--focus`)**:
    - `--max-tokens` (standart `12000`, `len(text) // 4`): kamida top-1 fayl chiqarilishini kafolatlaydi; byudjet yoki `--max-files` sabab tushib qolgan fayllar soni, taxminiy tokenlari va asosiy kataloglari `stdout` oxirida ixcham xulosa sifatida ko'rsatiladi.
    - `--focus <keywords>`: yo'l, framework tegi yoki ajratilgan simbollarda uchragan kalit so'zlarga `+1000` ustuvorlik beradi.
  - `SKILL.md`, `README.md` va `tests/test_phase3_budget.py` qo'shildi.

## Jarayonda
- Phase 1–3 testlarini to'liq ishga tushirish va `origin main` ga push qilish.

## Keyingi qadamlar
- Zarurat bo'lsa Phase 4 uchun Go/SQL qo'llab-quvvatlovi yoki `.hydrogen_cache.json` inkremental kesh mexanizmini ko'rib chiqish.

## Muhim qarorlar
- Kam xotira sarfi uchun ikki bosqichli yondashuv tanlandi: avval faqat yo'llar (`rel_path`) yig'ilib dastlabki reyting qilinadi, so'ngra fayllar birma-bir o'qilib to'liq fayl matni darhol xotiradan bo'shatiladi va faqat ixcham skelet yozuvlari (`_CandidateRecord`) yakuniy reyting hamda `--max-tokens` byudjetlash uchun saqlanadi.
- `.gitignore` tizimida `*` belgisi `/` ni kesib o'tmasligi uchun Python `fnmatch` o'rniga aniq glob-to-regex kompilyatori (`_compile_gitignore_regex`) yozildi.
