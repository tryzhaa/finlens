# Decisions

## Week 1
- **Masking:** vendor names and vendor GSTINs are business identifiers and stay. Phone, email, standalone PAN, UPI ID and bank account are personal and get tokenised. A GSTIN contains a PAN, so the PAN rule must not match inside it.
- **Split by template:** training documents use templates T1-T4; dev and test use T5-T6. A model cannot score well on dev by memorising a training layout. Dev and test share T5 and T6.

## Week 2
- **Baseline:** prompt v1 scored 15.7% field accuracy on dev. 82 of 119 replies were rejected: `$` for INR, the tax rate instead of the amount, dates left as printed, nested objects.
- **Fix (v2):** the output schema now restricts amounts and dates by pattern, and the prompt spells out each rule. Result: 88.0% overall, 99.7% on text PDFs, no rejected replies.
- **Open failure:** on template T5 with a long vendor name, the model returns the title "TAX INVOICE - ORIGINAL" as the vendor (4 documents).
- **Open failure:** the 14 scanned documents are not read (no OCR yet).
- **Strict validation:** one invalid field rejects the whole document. Partial data should not reach approval, but it makes accuracy drop sharply when this happens.
- **Not extracted yet:** line items. Add them when week 5 SQL needs them.
- **Review fixes:** the baseline moves only with `--update-baseline`; each field is gated on its own; every arrival is stored in `receipts`, so repeated files are not lost.
- **The v1 score cannot be reproduced:** the v1 prompt and replies were never committed.
- **To decide before week 8:** whether to add a layout used only by test. As it stands, test measures familiar layouts.
