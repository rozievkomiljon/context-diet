# Contributing to Context Diet

Thank you for helping improve **Context Diet**!

## Engineering Principles

1. **Zero core runtime dependencies**: Everything under `src/context_diet/core/` and `src/context_diet/models.py` must use only the Python 3.10+ standard library.
2. **Optional adapters stay optional**: Integrations such as MCP (`mcp>=1.0.0`) belong under `src/context_diet/adapters/` and `[project.optional-dependencies]`.
3. **Deterministic & local-first**: Never require network access, LLM APIs, or non-deterministic ordering in the core engine.
4. **Preserve standalone parity**: `python scripts/extract_skeleton.py ...` and `context-diet ...` must produce identical results.

## Local Development Setup

```bash
git clone https://github.com/rozievkomiljon/context-diet.git
cd context-diet

# Run all unit & integration tests
python -m unittest discover -s tests -v

# Run benchmarks and demo
python benchmarks/run_benchmarks.py
python examples/demo.py
```

## Good First Issue Ideas

- Add Go (`.go`) structural parser (`struct`, `interface`, `func`, receiver methods, `go.mod` / local imports) under `src/context_diet/core/parsers/`.
- Add FastAPI router prefix resolution (`APIRouter(prefix="/v1")`) to tag full endpoint paths in Python skeletons.
- Add optional `tiktoken` extra benchmark comparison script under `benchmarks/` (keeping core zero-dependency).
- Add SQL / Prisma schema (`schema.prisma`) structural skeleton extractor.

## Pull Request Checklist

- [ ] All tests pass (`python -m unittest discover -s tests -v`).
- [ ] New features include targeted `unittest` coverage.
- [ ] No sensitive files, test artifacts, or external dependencies added to core.
- [ ] Documentation updated where CLI flags or outputs changed.
