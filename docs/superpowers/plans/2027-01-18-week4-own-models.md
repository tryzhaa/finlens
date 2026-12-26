# Week 4: Own models

**Goal:** a field NER and a document classifier trained by us, compared with stronger baselines and with the LLM.

**Spec:** `docs/design.md` (week 4).

## Constraints
- Train on the `train` split only (layouts T1-T4, PO1, CN1, RC1). Score on `dev`. Never read `test`.
- No setting is tuned on dev: epochs and learning rates are fixed before the first dev score.
- Training libraries go in the `train` dependency group, so CI does not install them.
- Model files are not committed. The results table is.
- Synthetic data only. Never commit or push without the owner's permission.

## Tasks
1. **Gold labels** `training/labels.py`: `spans(text, doc) -> [(start, end, LABEL)]` from the generator's
   layouts, failing loudly if a printed value is not found. Test on every train and dev document.
2. **Decoding** `training/fields.py`: `fields_from_spans(text, spans) -> dict`, so NER is scored with the
   same `field_correct` as the LLM.
3. **NER** `training/ner.py`: spaCy (from blank) and a fine-tuned DistilBERT token classifier.
4. **Classifier** `training/classify.py`: title rule, small PyTorch bag-of-words, fine-tuned DistilBERT.
5. **Report** `training/report.py` writes `evals/models.md`: per-field accuracy with 95% intervals,
   classifier accuracy with and without the title line, and name finding in free text.

## Review focus
- Labels must point at the right occurrence: a subtotal can also appear as a line amount.
- Long invoices exceed DistilBERT's 512 tokens and must not be cut off.
- A predicted span that is not a valid amount or date counts as wrong, not as a crash.
- All three extractors are scored on the same documents.
