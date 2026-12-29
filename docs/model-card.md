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

## Measured on the frozen test split
Run once, on 29 December 2026, at commit 54f51ec, after all changes to the pipeline.

| Measure | Dev | Test |
|---|---|---|
| Field accuracy | 99.2% | 99.2% |
| Bad invoices queued | 100% | 100% (68 of 68) |
| Clean invoices queued | 15.4% | 6.2% |
| Approved without a person | 37.0% | 38.8% |
| Bad among approved | 0% | 0% |
| Questions answered correctly | 92% | 78% (31 of 40) |
| Citations correct | 88% | 72% |

Test invoices use the same two layouts as dev, so this measures new documents, not new layouts. The rules
were written from the same definitions that planted the errors. Real performance will be lower.

## Where it fails
- **Questions phrased in ways the prompt has not seen.** On test, all 4 risk questions were wrong: 3 asked
  which invoice was received more than once and got "not found"; 1 about a total that does not add up got too
  many invoices. Dev scored 4 of 4 on other risk wordings.
- **Line-item questions:** 5 of 10 on test (7 of 10 on dev). The model judges each page and misses some.
- **Planted text:** 19% of 42 injection attacks still succeed, mostly false statements in plain wording.
- **Vendor names** are sometimes read as the page title; code corrects known vendors only.
- **Scans** here are clean renderings with noise added. Real photos and handwriting are untested.
- **Line items are not extracted,** so line arithmetic and order quantities are not checked.

## Risks and controls
| Risk | Control | What remains |
|---|---|---|
| Wrong approval | Code decides; anything unread or doubtful is queued | An error the rules do not describe is approved |
| Changed bank account | Compared with the vendor master | The master itself is trusted |
| Personal data reaching a model or log | Masked first; the question login cannot read originals | Names in running text are not masked |
| Model-written SQL | Single SELECT, checked, run by a read-only login | The checker alone can be bypassed; the login is the barrier |
| Prompt injection | Hidden text dropped, instruction lines removed, code checks | Plain false statements |
| Cost | Daily cap, rate limit, login | The cap can be passed by one call |
| Accountability | Append-only audit log, human queue | The database owner can remove the triggers |

## Monitoring if it were used
Watch the share queued and its reasons, how often reviewers overturn a queue decision, how often a vendor is
unknown, and time and cost per call (`var/trace.jsonl` or Langfuse). Sample approved invoices and check them:
a falling queue rate with no sample is not evidence of quality. Score a frozen set again after any change of
model or prompt.

## Regulation
The human queue, audit log and masking follow ideas in RBI's FREE-AI report and India's DPDP Rules. This is
alignment in design only. **No compliance is claimed** and no legal review has been done.
