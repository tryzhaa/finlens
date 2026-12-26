# Own models (dev)

Trained on 320 documents in layouts T1-T4, PO1, CN1 and RC1. Scored on layouts they
never saw. Synthetic documents, scans excluded. Intervals are 95%.

The LLM's prompt was tuned on dev and it reads masked text, so it is not a like-for-like
comparison. The bag-of-words model was first scored under-trained; its step count was raised
until it fitted the training data, after dev scores had been seen.

## Invoice fields (105 invoices)

| Extractor | Field accuracy | All fields right | Short (91) | Multi-page (14) | Training invoices | s/doc |
|---|---|---|---|---|---|---|
| qwen2:7b (LLM, not trained here) | 99.7% (99.4%-99.9%) | 96.2% (90.6%-98.5%) | 99.7% | 100.0% | - | 3.3 |
| spaCy NER (ours) | 90.5% (89.0%-92.1%) | 41.0% (32.0%-50.5%) | 90.3% | 92.3% | 100.0% | 0.003 |
| DistilBERT NER (fine-tuned) | 93.6% (90.6%-96.3%) | 81.0% (72.4%-87.3%) | 99.4% | 55.5% | 100.0% | 0.011 |

| Field | qwen2:7b (LLM, not trained here) | spaCy NER (ours) | DistilBERT NER (fine-tuned) |
|---|---|---|---|
| number | 100.0% | 100.0% | 99.0% |
| vendor | 96.2% | 100.0% | 100.0% |
| vendor_gstin | 100.0% | 100.0% | 95.2% |
| issue_date | 100.0% | 44.8% | 99.0% |
| due_date | 100.0% | 44.8% | 99.0% |
| currency | 100.0% | 94.3% | 85.7% |
| subtotal | 100.0% | 100.0% | 86.7% |
| cgst | 100.0% | 100.0% | 93.3% |
| sgst | 100.0% | 99.0% | 93.3% |
| igst | 100.0% | 97.1% | 91.4% |
| total | 100.0% | 97.1% | 86.7% |
| bank_account | 100.0% | 100.0% | 86.7% |
| po_number | 100.0% | 100.0% | 100.0% |

## Document type (139 documents)

| Classifier | With title | Title line removed | Training documents |
|---|---|---|---|
| Title rule | 100.0% (97.3%-100.0%) | 75.5% (67.8%-81.9%) | 100.0% |
| PyTorch bag of words (ours) | 72.7% (64.7%-79.4%) | 71.9% (64.0%-78.7%) | 100.0% |
| DistilBERT (fine-tuned) | 75.5% (67.8%-81.9%) | 75.5% (67.8%-81.9%) | 100.0% |

## Names in ordinary sentences

One sentence with an unseen name and unseen wording added to each dev document. The masking
rules find none of these, because there is no label.

| Model | Names found |
|---|---|
| spaCy NER (ours) | 61.2% (52.9%-68.8%) |
| DistilBERT NER (fine-tuned) | 89.9% (83.8%-93.9%) |
