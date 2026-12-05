# PROGRESS

## Maqsad
**Hydrogen** (`rozievkomiljon/context-diet`) — Python 3.10+ standart kutubxonasiga asoslangan, nol tashqi bog'liqlikka ega AST va strukturaviy skelet ajratuvchi CLI hamda universal AI Agent Skill (`SKILL.md`) tizimini yaratish.

## Bajarildi
- **Phase 1 (`38d23be`)**: Python AST va TS/JS leksik skaner, xato izolyatsiyasi, `--max-files`, `--stats`, `tests/test_phase1_core.py`.
- **Phase 2 (`40ecaba`)**: Rust (`.rs`) skaner, Django/DRF/FastAPI/Next.js/Tauri framework teglari, Django `urlpatterns`, `--lang`, `tests/test_phase2_frameworks.py`.
- **Phase 3 (`c827c12`)**: `.gitignore` parseri (`--no-gitignore`), arxitekturaviy reyting (`score_file`), `--focus`, `--max-tokens` byudjetlash va tushib qolgan fayllar xulosasi, `tests/test_phase3_budget.py`.
- **Phase 4 (Incremental Hash Caching and Multi-Format Output)**:
  - **Inkremental kesh dvigateli**:
    - Har bir fayl uchun `skeleton_lines`, `tags`, `raw_size`, `raw_chars`, `mtime_ns`, `sha256` va `error_comment` JSON keshda saqlanadi (`PARSER_VERSION = "4"`).
    - Standart holatda OS vaqtinchalik katalogida (`<temp>/hydrogen_cache/<repo_hash>.json`) saqlanadi — maqsadli omborni ifloslantirmaydi.
    - `--local-cache` (`<target>/.hydrogen_cache.json`, skanerdan avtomatik chiqarib tashlanadi) va `--no-cache` bayroqlari qo'shildi.
    - `(mtime_ns, raw_size)` mos kelsa tezkor hit; `mtime_ns` o'zgarib `raw_size` teng bo'lsa `sha256` tekshiruvi; `os.replace` orqali atomik yozish va read-only FS xatolaridan himoya.
    - `--stats` chiqishiga `Cache: X hits, Y misses` qo'shildi.
  - **Ko'p formatli chiqish (`--format markdown|json|tree`)**:
    - `markdown`: standart kod bloklari + tushib qolgan fayllar xulosasi.
    - `json`: `--max-tokens` byudjetiga rioya qiluvchi haqiqiy JSON (`meta`, `files`, `omitted`).
    - `tree`: yirik monorepolar uchun har bir faylga bitta ixcham qatorli simbol xulosasi (`path [Tags] -> ...`).
  - `SKILL.md`, `README.md` va `tests/test_phase4_cache_formats.py` qo'shildi.

## Jarayonda
- Phase 1–4 barcha testlarini ishga tushirish va `origin main` ga push qilish.

## Keyingi qadamlar
- Yangi tillar (Go, SQL) yoki IDE integratsiya qo'llanmalarini kerak bo'lganda kengaytirish.

## Muhim qarorlar
- Windows va POSIX tizimlarida atomik kesh yozish uchun kesh faylining o'z katalogida `tempfile.mkstemp` bilan vaqtinchalik fayl ochilib `os.replace` ishlatildi.
- `--format json` rejimida JSON tuzilmasi hech qachon o'rtadan kesilmasligi uchun fayllar token byudjeti asosida qo'shilib, yakuniy `diet_tokens` va `saved_pct` qiymatlari aniq hisoblab qayta yozildi.
