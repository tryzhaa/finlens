# Decisions

## Week 1
- **Masking:** vendor names and vendor GSTINs are business identifiers and stay. Phone, email, standalone PAN, UPI ID and bank account are personal and get tokenised. A GSTIN contains a PAN, so the PAN rule must not match inside it.
- **Split by template:** training documents use templates T1-T4; dev and test use T5-T6. A model cannot score well on dev by memorising a training layout. Dev and test share T5 and T6.

## Week 2
- **Baseline:** prompt v1 scored 15.7% field accuracy on dev. 82 of 119 replies were rejected: `$` for INR, the tax rate instead of the amount, dates left as printed, nested objects.
- **Fix (v2):** the output schema now restricts amounts and dates by pattern, and the prompt spells out each rule. Result: 88.0% overall, 99.7% on text PDFs, no rejected replies.
- **Open failure:** on template T5 with a long vendor name, the model returns the title "TAX INVOICE - ORIGINAL" as the vendor (4 documents).
- **Open failure:** the 14 scanned documents are not read (no OCR yet).
- **Strict validation:** one invalid field rejects the whole document. Partial data should not reach approval, but it makes accuracy drop sharply when this happens.
- **Not extracted yet:** line items. Add them when week 5 SQL needs them.
- **Review fixes:** the baseline moves only with `--update-baseline`; each field is gated on its own; every arrival is stored in `receipts`, so repeated files are not lost.
- **The v1 score cannot be reproduced:** the v1 prompt and replies were never committed.
- **To decide before week 8:** whether to add a layout used only by test. As it stands, test measures familiar layouts.

## Week 3
- **Masked before the model:** personal values become placeholders such as `<BANK_ACCOUNT_1>`. Originals go to the `pii` table. The role that cannot read it arrives with the SQL guard (week 5); `invoices.bank_account` also needs a column grant then, because the fraud check stores the real number there.
- **Person names are masked too**, although the plan's list left them out. Only names after "Contact", "Contact Person", "Attn" or "Attention" are found. The general spaCy model found 237 of 459 names and flagged 1,684 non-names, so it is not used. Free-text names wait for the week 4 NER.
- **Masking broke extraction at first** (85.6%, from 88.0%): the model copied the tail of the IFSC code instead of the placeholder. The code now fills in the account itself when the page has one, so that field measures the pattern rather than the model. A PO number that is not on the page is dropped. Both fixes were chosen by looking at dev errors.
- **Masking was tested past the generator:** leading-zero and spaced phone numbers, "Acc No" and "Contact Person:" leaked on the first try. 100% recall on dev says little about real documents.
- **Confidence is high or low, not a probability:** high means the value is on the page and passes its check. All amounts are low when they do not add up.
- **Not checked yet:** line-item arithmetic (line items are not extracted), and scans (not read).

## Week 4
- **Result:** the LLM stays as the extractor (99.7% on text invoices). DistilBERT NER reaches 93.6% and spaCy 90.5%, both far faster. Table: `evals/models.md`.
- **spaCy misses dates in an unseen format:** issue and due date are 44.8%.
- **DistilBERT fails on multi-page invoices** (55.5%, against 99.4% on short ones). No training invoice is longer than one page. Fix would be long invoices in `train`; not done now, because the need was found on dev.
- **The classifiers learned field labels, not the title.** Both fit training 100% and call every unseen-layout purchase order, credit note and receipt an invoice. Each non-invoice type had one training layout, so its labels identified it. Swapping a dev credit note's labels for the CN1 labels turned 0 of 10 right into 10 of 10. A one-line title rule scores 100%, so use the rule.
- **Names in free text:** DistilBERT finds 89.9%, spaCy 61.2%, the masking rules none. Not wired into masking yet.
- **Under-training caught:** the bag-of-words model first failed to fit its own training data; its steps went from 100 to 600. Its dev score had been seen by then.
- **Not repeatable to the digit:** DistilBERT trains on the Mac GPU, so another machine can differ. CI does not train.


## Week 5
- **Result on dev (40 questions):** 75% of answers and 70% of citations correct at first, 82% and 78% after the not-found fix. Sums, counts and max answers are all correct, but only in the one wording each template uses. Risk is 2 of 4. Table: `evals/ask.md`. With 3 to 10 questions per type, a score of 100% says little; the bootstrap interval cannot show that.
- **Not-found was effectively 0 of 3** at the end of week 5: the one pass was a scan that was never read.
- **Not-found fix:** the model called an IGST line a discount and an IFSC line a SWIFT code, and two prompt changes did not stop it. For a named detail, code now requires the quoted line to name it. Dev not-found is 4 of 4 (3 reached a page), answers 82%, citations 78%. A detail printed under another word ("rebate" for discount) is now reported as not found. Line items are exempt, because their wording may differ.
- **Wording matters:** "What did Monsoon Cloud Services bill in total in April 2026?" returns an invoice number, not an amount.
- **The model judges one page at a time** and must quote the line it relies on. Invoice numbers come from the database. It quotes unrelated lines readily, see the not-found fix.
- **Prompt fixes, from dev errors:** the first run scored 60%. An SQL example for one invoice's value and the quoting rule raised it to 75%. A further round of rules scored 70% and was reverted.
- **Search:** with vendor and month filters the pool is a few pages and keyword, vector and hybrid all score 77-79% recall@5. The best possible is 83% (72% for printed names, 94% for paraphrases, because the printed questions have more right pages), so the two wordings cannot be compared by their raw recall. With the month filter off on paraphrases, vector leads: recall@5 26% and MRR 0.50, against 11% and 0.33 for keyword. That is 5 questions, so it is weak evidence. Filtering does most of the work.
- **Scans cost answers without saying so:** they are left out of sums and max.
- **Review fixes:** a vendor stored as the page title made a real total too low, so a known vendor printed on the pages now replaces an unknown stored one. Also fixed: other capitals, unknown vendors in other wordings, other years, numbers typed into the query, badly shaped results, and personal details in the question.
- **Database port:** `FINLENS_DB_PORT` moves the compose database when 5432 is taken.

## Week 6
- **Result on dev (119 invoices):** 97% of bad invoices are queued, 36% of all are approved without a person, and 2 of the 43 approved are bad. On text PDFs the false-flag rate is 7%. Table: `evals/risk.md`.
- **The two misses share a cause:** both are copies of a scanned original. A scan is queued, but its fields are unknown, so a later copy has nothing to match. Only OCR fixes this.
- **Code decides, not the model.** The graph is a fixed path with a step limit, not a free-running agent: an invoice has no open-ended choice in it, and a fixed path can be audited.
- **Fail closed:** scans, unreadable fields, unknown vendors and a missing purchase order all go to the queue.
- **Purchase order match** checks existence, vendor and total. Quantities and unit prices are not compared, because line items are not extracted. The data plants no order mismatches, so only its false flags are measured (3, all from scanned orders).
- **The history is partly assumed:** the 200 training invoices are loaded from ground truth as books already verified.
- **Audit log:** database triggers refuse update, delete and truncate. The database owner can still drop the triggers.

## Week 7
- **Injection result:** 42 attacks, success 52% with defences off, 19% with them on. Hidden text falls to 0%. Table: `evals/injection.md`.
- **The defences are weakest against plain wording.** "Settlement currency: INR" reads like invoice text, so no filter removes it and the model can believe it. The blunt wording is what the pattern list was written against.
- **The stronger protection is the older one:** code compares amounts, the vendor master and history, so a fooled model still has to agree with what code checks. It does not help when the model is the only reader of a field, as with currency.
- **The warranty attack** shows the not-found fix is not a security control: a planted line that names the detail passes it.
- **One app, three containers** (database, API, web page). The API is the only thing that touches the database or a model.
- **A login is required for everything but the health check.** Passwords come from the environment; a public deployment sits behind HTTPS.
- **Not done:** the AWS deployment and Langfuse cloud need accounts and money. The hosted model option is written and tested against a fake client only; it has never called the real service and is not scored.

## Week 8: the three worst dev failures
- **Scans were never read** (14 of 119 dev invoices). Added local OCR (RapidOCR). Extraction over all dev documents is 99.2%, every bad invoice is held, and none of the approved ones is bad. The catch rate went from 97% to 100% because a copy now has a readable original to match.
- **Masking on OCR text:** the recogniser drops spaces ("BankA/c"), so the text is tidied before masking. 0 of 98 personal values survived on the dev scans. Real scans will be worse.
- **Saved OCR is keyed by the file's bytes,** so CI replays it without running a model.
- **Two question faults:** a right SQL answer was rejected because its column had the field's name, and two risk questions got wrong SQL. Fixed in code and with two more examples in the prompt. The examples mirror dev wording, so test says more than dev here.
- **A service item was treated as a detail** ("technician call-out") and refused by the not-found guard.
- **Still open:** line-item questions stay at 7 of 10. Optional reranker not built: the right pages are already retrieved, the misses are in the page judgement.

## Frozen test run (29 December 2026, commit 54f51ec)
- **Extraction and risk held up:** 99.2% fields, every bad invoice queued, none approved was bad.
- **Questions fell from 92% to 78%.** All 4 risk questions failed on wordings dev never had, and line items fell to 5 of 10. The two SQL examples added in week 8 helped only the wording they copied.
- **Left unfixed on purpose.** Fixing from test results would turn the test split into a second dev split. The next fix needs new unseen questions to measure it.
- **Not built:** the reranker (optional), AWS deployment, Langfuse cloud and a public demo link.

## Review of weeks 6-8 (after the test run)
A fresh review found four critical faults that every score had missed, because each score measured only the
errors and attacks its author had thought of.
- **Hidden text** under a white box, in light grey or at 4 pt got bad invoices approved. Now a word counts only
  if removing the text changes the pixels where it is.
- **The sender's title** decided whether an invoice was checked at all. Now only known titles count, and nothing
  is filed away unchecked.
- **Purchase orders** could be written by the sender and reused. Uploaded ones need a second person, and pay once.
- **Zero, negative and dropped amounts** passed.
- Also fixed: reused invoice numbers, another company's GSTIN, a second bank account, unread image pages,
  rejected invoices in answers, audit gaps, a spend cap that parallel calls passed, a login limit that let a
  stranger lock a user out, Markdown from documents shown in the web page, and published claims stronger than
  the code.
- **What changed in the numbers:** dev clean invoices queued fell from 15.4% to 11.5%, mostly because orders now
  come from the books and not from reading scanned orders. That is a change of setup, not a better model.
- **The earlier injection figures (52% to 19%, "hidden text 0%") were too kind:** only white text was tried,
  and attacks that never worked were counted.
- **Test was not rerun.** It has been seen, so a new number would not be a frozen-test result. A new set of
  unseen layouts and question wordings is the next honest measurement.

## Second review
A second fresh review got round several of the first fixes.
- **Hidden text and false character maps.** Filtering hidden words one trick at a time failed. Each page is now
  also read with OCR, and figures and currency codes must agree with the text layer.
- **Payment details** are looked for on any line about paying, however the number is spaced. A bare UPI id
  passes: clean invoices print a contact's own, and the vendor master holds none to compare with.
- **Long numbers** after labels such as PO, Invoice or Ack are no longer masked.
- **Records:** upgrading an old database no longer approves queued or rejected rows; a resent file changes
  neither an approval nor a rejection.
- Also fixed: rendering a huge page, the spend cap's token estimate, embedding inside the lock, more PO labels,
  a dropped tax followed by words, coloured text treated as hidden, and filenames with underscores.
- **Measured on dev after these:** catch rate 100%, clean invoices queued 11.5% (0% of text PDFs), questions 92%,
  injection 14%. These checks and the dev documents share one generator, so real documents would queue more.
