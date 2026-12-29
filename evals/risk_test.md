# Risk and approval (test)

Run 2026-12-29 with qwen2:7b. 116 invoices, 68 with a planted error, 15 scanned. Synthetic data, and the rules follow the same definitions that planted the errors, so optimistic.

| Measure | All | Text PDFs only |
|---|---|---|
| Catch rate (bad invoices queued) | 100.0% | 100.0% |
| False-flag rate (clean invoices queued) | 6.2% | 0.0% |
| Straight-through rate (approved without a person) | 38.8% | 41.6% |
| Bad among approved | 0.0% | 0.0% |

| Planted error | Invoices | Named as the reason | Queued for any reason |
|---|---|---|---|
| bank_mismatch | 6 | 100% | 100% |
| due_before_issue | 6 | 100% | 100% |
| duplicate | 10 | 100% | 100% |
| missing_tax_id | 8 | 100% | 100% |
| near_duplicate | 7 | 100% | 100% |
| tampered_total | 7 | 100% | 100% |
| unusual_amount | 8 | 100% | 100% |
| wrong_currency | 6 | 100% | 100% |
| wrong_tax_type | 10 | 100% | 100% |
