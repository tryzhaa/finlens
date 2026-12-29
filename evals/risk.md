# Risk and approval (dev)

Run 2026-12-29 with qwen2:7b. 119 invoices, 67 with a planted error, 14 scanned. Synthetic data, and the rules follow the same definitions that planted the errors, so optimistic.

| Measure | All | Text PDFs only |
|---|---|---|
| Catch rate (bad invoices queued) | 100.0% | 100.0% |
| False-flag rate (clean invoices queued) | 15.4% | 6.8% |
| Straight-through rate (approved without a person) | 37.0% | 39.0% |
| Bad among approved | 0.0% | 0.0% |

| Planted error | Invoices | Named as the reason | Queued for any reason |
|---|---|---|---|
| bank_mismatch | 9 | 89% | 100% |
| due_before_issue | 9 | 100% | 100% |
| duplicate | 5 | 100% | 100% |
| missing_tax_id | 7 | 100% | 100% |
| near_duplicate | 8 | 100% | 100% |
| tampered_total | 8 | 100% | 100% |
| unusual_amount | 7 | 100% | 100% |
| wrong_currency | 9 | 100% | 100% |
| wrong_tax_type | 5 | 100% | 100% |
