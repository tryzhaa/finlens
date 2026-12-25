# FinLens Week 2: Thin Slice and Evals

**Goal:** one command reads the dev invoices with a local LLM and writes an accuracy row to `evals/results.md`.

**Spec:** `docs/design.md` (week 2 row, spec sections 2 and 5)

## Constraints
- Model `qwen2:7b` through Ollama, temperature 0, fixed seed. It sits behind a small interface so it can be swapped.
- Money is `Decimal` in Python and `NUMERIC(14,2)` in Postgres.
- Tune on `dev` only. The runner refuses `test` without `--final`.
- LLM replies are cached in `evals/cache/` (tracked), so CI replays them without a model.
- A scanned PDF has no text. It fails cleanly and counts as wrong until OCR is added.
- No commits without the owner's permission.

## Tasks (test first)
1. `ingest/pdf.py`: `read_pages(path) -> list[Page]`, rebuilding table rows from word positions; `NoTextError` for scans.
2. `extract/`: `InvoiceFields` (Pydantic), `llm.py` (Ollama client and cache), `extract(text, llm)` with one retry.
3. `store/`: Postgres schema and idempotent save, keyed on file hash.
4. `evals/`: field scoring with confidence intervals, `python -m evals.run`, regression gate against `evals/baseline.json`.
5. CI replay with a Postgres service, `docker-compose.yml`, README.

**Left out on purpose:** line items (not needed until week 5 SQL), OCR, masking (week 3).
