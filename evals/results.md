# Results

Field accuracy over invoices, with a 95% interval. Rows with 0 scans were read with OCR; in earlier rows scans were not read and count as wrong.
Limits: synthetic documents, and the prompt was tuned on dev. Test uses the same layouts as dev (T5, T6),
so it measures new documents in familiar layouts, not unseen layouts.

| Date | Split | Model | Prompt | Docs | Field accuracy | Text PDFs only | All fields right | Scans | Invalid | s/doc | Tokens/doc |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-25 | dev | qwen2:7b | v1 | 119 | 15.7% (10.2%-21.8%) | 17.8% | 0.0% | 14 | 82 | 6.1 | 1554 |
| 2026-12-25 | dev | qwen2:7b | v2 | 119 | 88.0% (82.0%-93.1%) | 99.7% | 84.9% | 14 | 0 | 3.3 | 918 |
| 2026-12-25 | dev | qwen2:7b | v3 | 119 | 85.6% (79.7%-90.7%) | 97.1% | 56.3% | 14 | 0 | 3.3 | 909 |
| 2026-12-25 | dev | qwen2:7b | v3 | 119 | 88.0% (82.0%-93.1%) | 99.7% | 84.9% | 14 | 0 | 3.3 | 909 |
| 2026-12-29 | dev | qwen2:7b | v3 | 119 | 99.2% (98.6%-99.6%) | 99.2% | 89.9% | 0 | 0 | 3.8 | 911 |
| 2026-12-29 | test | qwen2:7b | v3 | 116 | 99.2% (98.7%-99.6%) | 99.2% | 89.7% | 0 | 0 | 3.5 | 966 |
| 2026-12-29 | dev | qwen2:7b | v3 | 119 | 99.2% (98.6%-99.6%) | 99.2% | 89.9% | 0 | 0 | 3.8 | 911 |
| 2026-12-29 | dev | qwen2:7b | v3 | 119 | 99.2% (98.6%-99.6%) | 99.2% | 89.9% | 0 | 0 | 3.8 | 911 |
