# FinLens Week 1: Foundation and Data Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tested project skeleton and a reproducible synthetic dataset that is hard enough to give meaningful scores.

**Architecture:** `data/make_data.py` stays the entry point and calls small modules in `data/gen/`. Validation logic the app will also need (GSTIN, money) lives in `src/finlens/validate/`, and the generator imports it. Ground truth and questions are computed from the generated records, never typed by hand.

**Tech Stack:** Python 3.12, uv, reportlab, PyMuPDF, Pillow, pytest, ruff, GitHub Actions.

**Spec:** `docs/design.md`

## Global Constraints

- `requires-python = ">=3.12"`.
- Everything is invented: no real people, companies or documents. Emails end in `.example.com`.
- Money is `Decimal`, 2 places, `ROUND_HALF_UP`; JSON stores it as a string (`"16520.00"`).
- Same seed gives byte-identical `ground_truth.json` and `questions.json`.
- Generated documents go to `data/out/` (gitignored). `data/ground_truth.json` and `data/questions.json` are tracked.
- **Never commit or push without the owner's permission.** Each "Commit" step means: ask first.

## Review Focus

- A "clean" document that accidentally breaks a rule: expected zero violations (Task 4).
- A duplicate and its original landing in different splits: expected same split (Task 4).
- A question with two valid answers, such as a tied largest total: expected not generated (Task 6).
- A long table splitting across pages and losing rows: expected every item printed once (Task 5).
- A PAN pattern matching inside a GSTIN: expected PII labels to mark standalone PANs only (Task 3).

---

### Task 1: Repository and project skeleton

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `src/finlens/__init__.py`, `tests/test_smoke.py`, `.github/workflows/ci.yml`, `docs/design.md`, `docs/decisions.md`

**Interfaces:**
- Produces: `uv run pytest` and `uv run ruff check .` work; pytest `pythonpath = ["src", "data"]`.

- [ ] **Step 1:** Run `git init` in `finlens/`. Check `git rev-parse --show-toplevel` ends in `/finlens`.
- [ ] **Step 2:** Write `pyproject.toml` (dependencies `reportlab`, `pymupdf`, `pillow`; dev `pytest`, `ruff`) and `.gitignore` (`.venv/`, `__pycache__/`, `.env`, `data/out/`, `data/invoices/`, `.DS_Store`).
- [ ] **Step 3:** Add `test_package_imports` (`import finlens`), then run `uv run pytest`. Expected: 1 passed.
- [ ] **Step 4:** CI workflow on push and pull request: `astral-sh/setup-uv`, `uv sync`, `uv run ruff check .`, `uv run pytest`.
- [ ] **Step 5:** Copy the spec to `docs/design.md`. Start `docs/decisions.md` with the masking and template-split decisions.
- [ ] **Step 6:** Commit (ask first).

### Task 2: GSTIN and money validators

**Files:**
- Create: `src/finlens/validate/__init__.py`, `validate/gstin.py`, `validate/money.py`
- Test: `tests/test_validate.py`

**Interfaces:**
- Produces: `check_digit(first14: str) -> str`; `make_gstin(state: str, pan: str, entity: str = "1") -> str`; `is_valid_gstin(value: str) -> bool`; `money(value: str | int | Decimal) -> Decimal`.

- [ ] **Step 1: Write the failing tests**

```python
def test_make_gstin():
    assert make_gstin("32", "ZZZPK0001A") == "32ZZZPK0001A1ZC"
    assert make_gstin("29", "ZZZPM0003C") == "29ZZZPM0003C1ZR"

@pytest.mark.parametrize("bad", ["32ZZZPK0001A1Z1", "32ZZZPK0001A1Z", "", "32zzzpk0001a1zc"])
def test_rejects_bad_gstin(bad):
    assert not is_valid_gstin(bad)

def test_money_rounds_half_up():
    assert money("2.005") == Decimal("2.01")

def test_money_rejects_float():
    with pytest.raises(TypeError):
        money(2.5)
```

- [ ] **Step 2:** Run `uv run pytest tests/test_validate.py`. Expected: FAIL (import error).
- [ ] **Step 3: Implement.** Format is 2 digits, a 10-character PAN, entity, `Z`, check digit. The check digit:

```python
A = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
def check_digit(first14: str) -> str:
    total = sum(sum(divmod(A.index(c) * (1 + i % 2), 36)) for i, c in enumerate(first14))
    return A[(36 - total % 36) % 36]
```

- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit (ask first).

### Task 3: Fictitious world and clean documents

**Files:**
- Create: `data/gen/__init__.py`, `data/gen/world.py`, `data/gen/documents.py`
- Test: `tests/test_documents.py`

**Interfaces:**
- Consumes: `make_gstin`, `money`.
- Produces: `VENDORS: list[Vendor]` (name, state, gstin, prefix, contact_person, phone, email, pan, upi, bank_account, ifsc); `build_clean(seed: int) -> list[dict]`.
- Record keys: `id, doc_type, number, template, split, vendor, vendor_gstin, vendor_state, buyer, buyer_state, issue_date, due_date, currency, items, subtotal, cgst, sgst, igst, total, bank_account, po_number, pii, planted_errors`. `pii` is a list of `{type, value}` for every personal value printed.

Values: 12 vendors, at least 4 outside state `32` (the buyer's). Counts: 300 invoices, 60 purchase orders, 60 credit notes, 60 receipts. Invoice templates `T1`–`T6`; T1–T4 hold 200 `train` invoices, T5–T6 hold 100 split `dev`/`test`. Each other type has 2 templates, one held out. Same state gives CGST 9% + SGST 9%; different state gives IGST 18%.

- [ ] **Step 1: Write the failing tests:** `test_counts_by_type` (the counts above); `test_tax_type_follows_state` (`igst == 0` when states match, else `cgst == sgst == 0`); `test_clean_arithmetic` (items sum to subtotal; subtotal + taxes == total; `due_date >= issue_date`); `test_train_templates_never_in_dev_or_test`; `test_same_seed_same_records`; `test_pii_has_no_pan_taken_from_gstin`.
- [ ] **Step 2:** Run `uv run pytest tests/test_documents.py`. Expected: FAIL.
- [ ] **Step 3:** Implement using one `random.Random(seed)`, with no global randomness.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit (ask first).

### Task 4: Planted errors

**Files:**
- Create: `data/gen/errors.py`
- Test: `tests/test_errors.py`

**Interfaces:**
- Consumes: `build_clean`.
- Produces: `ERROR_TYPES: tuple[str, ...]`; `plant(docs: list[dict], seed: int) -> list[dict]` (returns new list); `violations(doc: dict, earlier: list[dict]) -> set[str]`, the reference rule checker.

`ERROR_TYPES`: `tampered_total, missing_tax_id, due_before_issue, wrong_currency, unusual_amount, duplicate, near_duplicate, bank_mismatch, wrong_tax_type`. 15 new T5/T6 invoices per type (135), so invoices total 435. `unusual_amount` means more than 10 times the vendor's median. `near_duplicate` changes only the invoice number.

- [ ] **Step 1: Write the failing tests:** `test_fifteen_per_type`; `test_clean_docs_have_no_violations`; `test_violations_match_planted` (`violations(d, earlier) == set(d["planted_errors"])` for every invoice); `test_duplicate_shares_split_with_original`; `test_both_splits_get_each_type`.
- [ ] **Step 2:** Run `uv run pytest tests/test_errors.py`. Expected: FAIL.
- [ ] **Step 3:** Implement one small function per error type.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit (ask first).

### Task 5: Rendering, multi-page and scans

**Files:**
- Create: `data/gen/render.py`
- Test: `tests/test_render.py`

**Interfaces:**
- Consumes: document records.
- Produces: `render(doc: dict, path: Path) -> int` (page count); `scan(path: Path, seed: int) -> None` (replaces the PDF with image-only pages).

Six visibly different invoice layouts (field order, labels such as "Invoice No" / "Bill #", date formats, column order). 30 held-out invoices have 40 line items. 40 held-out documents are scanned: 150 dpi, rotation within 2 degrees, light noise.

- [ ] **Step 1: Write the failing tests:** `test_every_template_prints_number_and_total` (text read back with PyMuPDF); `test_long_invoice_has_two_pages_and_all_items_once`; `test_scan_has_no_text_layer`.
- [ ] **Step 2:** Run `uv run pytest tests/test_render.py`. Expected: FAIL.
- [ ] **Step 3:** Implement. Record the returned page count and each field's page number in the record.
- [ ] **Step 4:** Run the tests. Expected: PASS. Then open one PDF per template and check it by eye.
- [ ] **Step 5:** Commit (ask first).

### Task 6: Questions, entry point and labeling rules

**Files:**
- Create: `data/gen/questions.py`, `docs/labeling.md`
- Modify: `data/make_data.py` (replace the body with a call into `gen`)
- Test: `tests/test_questions.py`

**Interfaces:**
- Consumes: `build_clean`, `plant`, `render`, `scan`.
- Produces: `build_questions(docs: list[dict], seed: int) -> list[dict]` with keys `id, question, type, answer, sources [{file, page}], split`; `main(seed: int = 7, out: Path = HERE) -> None`.

At least 60 questions on at least 30 documents, half `dev`, half `test`: `lookup` 20, `sum` 10, `count` 8, `max` 6, `risk` 8, `not_found` 8. Labeling rules: exact duplicates count once; amounts are summed as printed; currencies are never mixed; a question with a tie or two matches is not generated; a citation is correct when file and page both match.

- [ ] **Step 1: Write the failing tests:** `test_question_mix`; `test_at_least_30_source_documents`; `test_answers_recompute` (recompute each sum, count and max from the records); `test_sources_are_held_out_documents` (for `lookup` and `risk`); `test_same_seed_same_files` (run `main` twice into `tmp_path`, compare the JSON bytes).
- [ ] **Step 2:** Run `uv run pytest tests/test_questions.py`. Expected: FAIL.
- [ ] **Step 3:** Implement, and write `docs/labeling.md` with the rules above.
- [ ] **Step 4:** Run `uv run pytest && uv run ruff check . && uv run python data/make_data.py`. Expected: all pass; summary prints document and question counts.
- [ ] **Step 5:** Commit (ask first). The `test` questions stay unused until week 8.
