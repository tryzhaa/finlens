# Risk and approval (dev)

Run 2026-12-29 with qwen2:7b. 119 invoices, 67 with a planted error, 14 scanned. Synthetic data, and the rules follow the same definitions that planted the errors, so optimistic.

| Measure | All | Text PDFs only |
|---|---|---|
| Catch rate (bad invoices queued) | 97.0% | 96.7% |
| False-flag rate (clean invoices queued) | 21.2% | 6.8% |
| Straight-through rate (approved without a person) | 36.1% | 41.0% |
| Bad among approved | 4.7% | 4.7% |

| Planted error | Invoices | Named as the reason | Queued for any reason |
|---|---|---|---|
| bank_mismatch | 9 | 89% | 100% |
| due_before_issue | 9 | 100% | 100% |
| duplicate | 5 | 80% | 80% |
| missing_tax_id | 7 | 100% | 100% |
| near_duplicate | 8 | 75% | 88% |
| tampered_total | 8 | 100% | 100% |
| unusual_amount | 7 | 86% | 100% |
| wrong_currency | 9 | 67% | 100% |
| wrong_tax_type | 5 | 100% | 100% |
