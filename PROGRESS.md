# PROGRESS

## Maqsad
**Hydrogen** (`rozievkomiljon/context-diet`) — Python 3.10+ standart kutubxonasiga asoslangan, nol tashqi bog'liqlikka ega AST va strukturaviy skelet ajratuvchi CLI hamda universal AI Agent Skill (`SKILL.md`) tizimini yaratish.

## Bajarildi
- **Phase 1 (`38d23be`)**:
  - Git ombori (`main`), `.gitignore`, Python AST ajratuvchi, TS/JS leksik ajratuvchi, past xotira oqimi, xato izolyatsiyasi, `--max-files` / `--stats`, `SKILL.md`, `README.md` va `tests/test_phase1_core.py` yakunlandi.
- **Phase 2 (Framework-Aware Intelligence & Multi-Language Expansion)**:
  - **Rust (`.rs`) skelet ajratuvchi**: `pub struct`, `struct`, `pub enum`, `enum`, `pub trait`, `trait`, `pub type`, `pub const`/`pub static`, `impl` / `impl<...> Trait for Type` bloklari, `pub fn` / `pub async fn` va `#[tauri::command]` / `#[derive(...)]` atributlari (ichki izohlar, lifetime `'a` va xom matnlar `r#"..."#` bilan xavfsiz ishlash).
  - **Framework-aware sarlavha teglari**:
    - Django: `[Django Models]`, `[DRF Serializers]`, `[Django URLs]` (`urlpatterns` ichidagi `path(...)` va `re_path(...)` yo'nalishlarini to'liq saqlash bilan).
    - FastAPI: `[FastAPI Routes]` (`@app.<method>` va `@router.<method>` dekoratorlari).
    - Next.js App Router: `page.*`, `layout.*`, `route.*`, `loading.*`, `error.*`, `middleware.*` fayllari uchun `(group)` guruhlarini hisobga olmasdan toza URL yo'lini hisoblash (`[Next.js Page: /dashboard/[id]]`, `[Next.js API Route: /api/auth]`).
    - Tauri: `#[tauri::command]` funksiyalari uchun `[Tauri Commands]` tegi.
  - **`--lang` CLI filtri**: vergul bilan ajratilgan til/kengaytma aliaslari (`py`, `python`, `ts`, `tsx`, `typescript`, `js`, `jsx`, `javascript`, `rs`, `rust`) va noto'g'ri qiymatlar uchun aniq `stderr` xato xabari hamda nol bo'lmagan chiqish kodi.
  - `SKILL.md`, `README.md` va `tests/test_phase2_frameworks.py` yangilandi.

## Jarayonda
- Phase 2 testlarini to'liq ishga tushirish va `origin main` ga push qilish.

## Keyingi qadamlar
- Phase 3 uchun qo'shimcha tillar (Go, SQL/migrations sxemalari) yoki o'zgarmagan fayllar uchun ixtiyoriy `.hydrogen_cache.json` keshlashni ko'rib chiqish.

## Muhim qarorlar
- Rust skanerida `'a` lifetime belgilarini JS/TS uslubidagi bir tirnoqli satr (`'...'`) bilan adashtirmaslik uchun alohida `_scan_rs_char_or_lifetime` va `_scan_rs_balanced` yozildi.
- Phase 1 testlari bilan to'liq moslikni saqlash uchun fayl sarlavhasi `## \`path\`` formatida qoldirilib, framework teglari uning davomiga (`## \`path\` [Django Models]`) qo'shildi.
- Django `urlpatterns` ro'yxati 70 belgili qisqartmaga tushmasligi uchun AST darajasida alohida `_extract_django_urlpatterns` yordamchisi orqali har bir `path(...)`/`re_path(...)` qatori to'liq chiqarildi.
