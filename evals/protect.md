# Protect and validate (dev)

Synthetic documents in regular formats, so these scores are optimistic. Names are found only
after a "Contact:" or "Attn:" label.

## Masking (139 documents with text; 20 scans not covered)

| Kind | Hidden | Printed | Recall |
|---|---|---|---|
| AADHAAR | 10 | 10 | 100.0% |
| BANK_ACCOUNT | 139 | 139 | 100.0% |
| EMAIL | 139 | 139 | 100.0% |
| PAN | 56 | 56 | 100.0% |
| PERSON | 139 | 139 | 100.0% |
| PHONE | 139 | 139 | 100.0% |
| UPI | 57 | 57 | 100.0% |

False masks: 0 of 679 placeholders.

## Checks on one invoice (119 invoices read)

Planted errors caught: 38 of 38. False flags: 3.

## Confidence

Wrong fields marked low: 11 of 13. Right fields marked low: 43 of 1534.
