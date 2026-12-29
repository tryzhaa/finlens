# Labeling rules

These decide what counts as a correct answer. Ground truth is computed from them by `data/gen/`.

- **Duplicates:** an exact copy (same vendor, number, date and total) counts once in sums and counts. A near-duplicate with a different number counts as its own invoice.
- **Amounts:** used as printed, even when the total is wrong. Flagging it is the risk check's job.
- **Currency:** sums and maximums cover INR invoices only. Currencies are never mixed.
- **Scope:** sum, count, max and risk questions cover invoices only, not purchase orders, credit notes or receipts.
- **Month:** the month of the issue date.
- **Ambiguity:** a question with a tie or two possible answers is not generated.
- **Citations:** correct when file and page both match. Sums and counts cite every contributing document; citing one copy of an exact duplicate is enough.
- **Line items:** the answer lists every invoice number of that vendor and month that carries the item, exact duplicates once. Cite each page that carries the item.
- **Not found:** the only correct answer is "not found", with no citation.
- **Splits:** tune on `dev`. Do not look at `test` results until week 8. Sum, count and max questions may also use training invoices from the same month.

## Risk rules

Invoices are judged in the order received (`received_at`, then id), using only those received before. The vendor master is `data/vendors.json`. The reference code is `violations()` in `data/gen/errors.py`.

| Error | An invoice has it when |
|---|---|
| `tampered_total` | subtotal + CGST + SGST + IGST differs from the total |
| `missing_tax_id` | no vendor GSTIN is printed |
| `due_before_issue` | the due date is earlier than the issue date |
| `wrong_currency` | the currency is not INR |
| `wrong_tax_type` | IGST is charged within one state, or CGST/SGST across states (vendor state from the master) |
| `bank_mismatch` | the bank account differs from the master |
| `unusual_amount` | the total is over 10 times the median of this vendor's earlier invoices, given at least 5 (the agent counts approved ones only) |
| `duplicate` | an earlier invoice has the same vendor, number, issue date and total |
| `near_duplicate` | not a duplicate, but an earlier invoice has the same vendor, issue date and total |

The agent also queues for reasons that are not planted error types: a repeated invoice number, another
company's GSTIN, a second account number, purchase order problems, and anything unread or unrecognised.

Only the later copy is flagged. Flagging the original as well counts as a false flag.
