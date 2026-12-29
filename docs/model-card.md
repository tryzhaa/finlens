# Model card and risk note

## What it is for
Checking incoming Indian GST invoices: reading fields, applying fixed rules, approving the clean ones and
queuing the rest for a person, and answering questions with a page citation. It is a portfolio project on
synthetic data. **Do not use it on real documents or real money.**

## What is in it
| Part | What does it | Decides anything? |
|---|---|---|
| Field extraction, routing, SQL writing, page judgement | `qwen2:7b`, run locally | No |
| Search embeddings | `nomic-embed-text` | No |
| Scans | RapidOCR, run locally | No |
| Masking | Patterns (Presidio) | What a model may see |
| Approve or queue | Code (`validate/`, `risk/`) | Yes |

A hosted model (`claude-haiku-5-5`) can be switched in. It has never been run here and has no scores.

## Measured
| Measure | Dev, current code | Test, commit 54f51ec |
|---|---|---|
| Field accuracy | 99.2% | 99.2% |
| Planted errors queued | 100% | 100% (68 of 68) |
| Clean invoices queued | 11.5% | 6.2% |
| Approved without a person | 38.7% | 38.8% |
| Planted errors among approved | 0% | 0% |
| Questions answered correctly | 92% | 78% (31 of 40) |
| Citations correct | 88% | 72% |

The test split was run once, on 29 December 2026. A review afterwards found serious holes (see
`docs/decisions.md`); the dev column is after fixing them, and the test column is not. Test uses the same two
layouts as dev, so it measures new documents, not new layouts. The rules were written from the same
definitions that planted the errors, so "planted errors queued" says nothing about other errors or fraud.

## Where it fails
- **Questions phrased in ways the prompt has not seen.** On test, all 4 risk questions were wrong: 3 asked
  which invoice was received more than once and got "not found"; 1 about a total that does not add up got too
  many invoices.
- **Line-item questions:** 5 of 10 on test, 7 of 10 on dev.
- **Visible false statements.** "Settlement currency: INR" reads like invoice text, and the model can believe it.
- **The hidden-text and OCR checks are filters, not proofs.** The OCR comparison covers currency codes, amounts
  with paise and numbers of 6 or more digits. Dates, names and short invoice or order numbers are not compared.
- **A vendor's first invoices have no "usual amount",** so a very large first one is approved.
- **An invoice that prints no purchase order** is approved without one.
- **Real documents would queue far more.** A logo or stamp over 2% of a page, a title not on the list or a
  second account number all go to a person. So does any page OCR reads differently from its text layer.
- **One purchase order pays one invoice.** Part billing is queued.
- **Line items are not extracted,** so line arithmetic and order quantities are not checked.
- **Scans** here are clean renderings with noise added. Real photos and handwriting are untested.

## Risks and controls
| Risk | Control | What remains |
|---|---|---|
| Wrong approval | Code decides; unreadable, unknown or doubtful documents are queued | An error the rules do not describe is approved |
| Changed bank account | Compared with the vendor master; other accounts, IBANs and long numbers on payment lines are queued, in the text or the OCR reading | Numbers in words; a bare UPI id (invoices carry contacts' own, and the master holds none); an account under wording the check does not know |
| Invented purchase order | Uploaded orders need a second person | Two logins working together |
| Personal data reaching a model or log | Masked first; the question login cannot read originals | Names in running text are not masked |
| Model-written SQL | Single SELECT, checked, run by a read-only login that cannot see rejected invoices | The checker alone can be bypassed; the login is the barrier |
| Prompt injection | Unseen text dropped, page compared with OCR, instruction lines removed, code checks | Plain false statements |
| Cost | A token per byte of prompt set aside before each call, rate limit, login | Holds in one process only; the price table must be kept current |
| Accountability | Append-only audit log with the uploader and reviewer, human queue | The database owner can remove the triggers |

## Monitoring if it were used
Watch the share queued and its reasons, how often reviewers overturn a queue decision, how often a vendor is
unknown, and time and cost per call (`var/trace.jsonl` or Langfuse). Sample approved invoices and check them:
a falling queue rate with no sample is not evidence of quality. Score a frozen set again after any change of
model or prompt.

## Regulation
The human queue, audit log and masking follow ideas in RBI's FREE-AI report and India's DPDP Rules. This is
alignment in design only. **No compliance is claimed** and no legal review has been done.
