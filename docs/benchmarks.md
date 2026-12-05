# Benchmarks & Methodology

Context Diet is evaluated on reproducible multi-language repository fixtures located under `benchmarks/fixtures/` using `benchmarks/run_benchmarks.py`.

## Token Estimation Disclaimer

All token counts reported by Context Diet's core engine use the **`chars_div_4`** heuristic (`len(text) // 4`). This is a deterministic, zero-dependency **estimate**—not an exact BPE/model tokenizer count. Byte sizes (`raw_bytes`, `selected_bytes`) are also reported directly for exact comparison.

## Reproducing the Benchmarks

```bash
python benchmarks/run_benchmarks.py
# Or JSON output with full file lists, byte counts, and warnings:
python benchmarks/run_benchmarks.py --json
```

## Fixture Suite

1. **Python / Django** (`benchmarks/fixtures/django_app`, 8 files):
   - Task: `"Validate password reset tokens in the Django accounts application"`
   - Budget: `--max-tokens 560`
   - Expected relevant files: `accounts/models.py`, `accounts/password_reset.py`, `accounts/tokens.py`, `accounts/urls.py`
2. **TypeScript / Next.js** (`benchmarks/fixtures/nextjs_app`, 6 files):
   - Task: `"Fix session cookie verification in Next.js API route"`
   - Budget: `--max-tokens 300`
   - Expected relevant files: `src/app/api/sessions/route.ts`, `src/lib/session.ts`
3. **Rust / Tauri** (`benchmarks/fixtures/tauri_app`, 4 files):
   - Task: `"Validate score in submit_exam_result Tauri command"`
   - Budget: `--max-tokens 280`
   - Expected relevant files: `src-tauri/src/commands.rs`, `src-tauri/src/models.rs`

## Measured Results

Measured on Windows 11 (Python 3.13.0) via `python benchmarks/run_benchmarks.py`:

| Scenario | Files (Sel/Tot) | Raw Est. Tokens | Selected Est. Tokens | Est. Reduction | Recall | Precision | Cold (ms) | Warm (ms) | Warm Cache |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Python / Django | 5/8 | 1049 | 571 | 45.6% | 1.00 | 0.80 | 11.40 | 6.59 | 8h/0m |
| TypeScript / Next.js | 3/6 | 549 | 295 | 46.3% | 1.00 | 0.67 | 6.19 | 6.37 | 6h/0m |
| Rust / Tauri | 3/4 | 389 | 297 | 23.7% | 1.00 | 0.67 | 4.14 | 1.96 | 4h/0m |

### Notes & Limitations

- Because these fixtures are compact (4–8 small files), Markdown scaffolding (`> Signals:` lines and fences) accounts for a larger fraction of output bytes than on production repositories where implementation bodies are much larger than signatures.
- In `Python / Django`, `tests/test_password_reset.py` was also selected alongside the 4 `accounts/` modules (`precision = 0.80`) because it directly tests password reset and fit within the 560-token budget; all 3 unrelated `billing/` and `test_billing.py` files were omitted.
- In `TypeScript / Next.js` and `Rust / Tauri`, 1 related test (`tests/session.test.ts`) or UI caller (`src/ExamSubmit.tsx`) was included alongside the 2 expected backend files (`recall = 1.00`, `precision = 0.67`).
- No parser warnings or errors were recorded (`warnings = []`).
