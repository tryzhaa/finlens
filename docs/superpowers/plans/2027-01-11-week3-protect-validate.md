# Week 3: Protect and validate

**Goal:** personal details never reach the model or the future index, and each extracted invoice is checked.

**Spec:** `docs/design.md` (week 3), `docs/labeling.md` (risk rules).

## Constraints
- Keep vendor name and vendor GSTIN. Tokenize phone, email, standalone PAN, Aadhaar, UPI, bank account.
- Person names are also tokenized (personal data, not needed by any field).
- Everything synthetic. Never commit or push without the owner's permission.
- Never read `test` split results.

## Tasks (test first for each)

1. **Masking** `src/finlens/protect/masking.py`: `mask(text) -> Masked(text, vault: {token: (kind, value)})`,
   `unmask(value, vault)`. Presidio pattern recognizers for the Indian formats; spaCy for person names.
   Tokens are `<KIND_n>`, numbered per document; the same value gets the same token.
2. **Validators** `src/finlens/validate/checks.py`: `check(fields, vendor_state) -> set[str]` with
   `tampered_total`, `due_before_issue`, `missing_tax_id`, `invalid_tax_id`, `wrong_currency`,
   `wrong_tax_type`. History rules (duplicate, bank, unusual amount) stay in week 6.
3. **Confidence** `src/finlens/extract/confidence.py`: `confidence(fields, text, vendors) -> {field: 'high'|'low'}`.
   High means the value is supported by the page text and passes the check that applies to it.
4. **Wire in and store**: mask before the model, unmask after, prompt v3, `pii` table for the originals.
   The read-only role that cannot see it arrives with the SQL guard in week 5.
5. **Measure** on dev: masking recall per kind, false-mask rate, validator catch and false-flag rates,
   share of wrong fields marked low. Field accuracy must not drop against the baseline.

## Review focus
- A PAN inside a GSTIN must stay untouched.
- Amounts, dates, invoice numbers and PO numbers must never be masked.
- A placeholder the model altered or invented must not be stored as a bank account.
- Personal details in other formats (no +91, hyphens, lower case) must still be masked.
- A validation retry must not send unmasked text.
