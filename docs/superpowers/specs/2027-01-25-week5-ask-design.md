# Week 5 design: ask and calculate

## Intent
Answer questions about invoices with a file and page citation, "not found" when the answer is not there,
and numbers taken from SQL. This is a portfolio project for a finance AI role, so every part gets a score.

## Goals
- All question types answered and scored on dev: lookup, sum, count, max, risk, not found, and a new
  type, line item ("Which Monsoon Cloud Services invoices from April 2026 include web hosting?").
- A comparison of keyword, vector and hybrid search.

## Not in this week
Agent, risk rules, API, UI, OCR, reranker, line-item extraction, unmasking names in free text.

## Must not happen
- A number in an answer that did not come from SQL.
- Question-time SQL reading `pii` or `invoices.bank_account`, or changing data.
- Tuning on test questions, or reading test results.

## Approaches
1. **Search the page text (picked).** Real retrieval with citations, and search methods can be compared.
   A "list every invoice" answer can miss one.
2. **Extract line items into a table.** Exact lists, and it allows a line-arithmetic check. Rejected for
   now: long invoices need 40 rows copied, and search would have little to do.

## How it works
1. **Index.** One chunk per page, masked text, stored in a `pages` table with its document, page number
   and a pgvector embedding from `nomic-embed-text` (Ollama). Train and dev invoices are indexed and
   stored, because a dev sum can include train invoices from the same month.
2. **Route.** One `qwen2:7b` call sends the question to SQL (stored fields) or to page text (everything
   else).
3. **SQL route.** The model writes one `SELECT`. It runs as a read-only role with access to `documents`,
   `receipts` and the `invoices` columns except `bank_account`, with a single-statement check, a table
   allow-list, a timeout and a log. The answer is filled from the result rows. Each cited page is the page
   of that document where the value used appears.
4. **Page-text route.** Code reads vendor, month and invoice number from the question and filters pages.
   Keyword search (BM25, copied from `malrag` with its tests) and vector search are fused with `rrf`. The
   model reads the top pages and returns matching invoices with file and page, or "not found".

## Line-item questions
- 10 dev and 10 test, added after the existing 60, which stay unchanged.
- The answer is the set of invoice numbers; sources are the pages that carry the item. Some but not all
  invoices of that vendor and month match.
- Half use the printed item name, half a paraphrase ("web hosting" for "Cloud hosting"), so keyword search
  cannot win by default.
- Invoices only; exact duplicates count once.

## Scoring
`evals/ask.py` writes `evals/ask.md`, with 95% intervals:
- Per question type: answer correct, and citations correct (file and page). For lists, sums and counts
  every contributing document must be cited.
- Search: recall@5 and MRR@10 for keyword, vector and hybrid on the line-item questions.
- CI replays saved model replies and embeddings and fails if a score drops.

## My calls, so check these
- **Search is also scored with the month filter off.** A vendor and month leave only a handful of pages,
  so with the filter on, all three methods would look alike.
- **Line-item questions avoid vendor-months that contain a scan,** so they measure search, not OCR. The
  existing questions that depend on a scan stay and count as wrong.
- **Filters are plain code, not the model:** vendor names and months are a short, known list.
- **Every dev result is optimistic:** synthetic data, prompts tuned on dev. With 10 questions per type or
  fewer, the intervals will be wide.

## Left to the builder
Prompts, module layout under `index/`, `ask/` and `sql/`, timeout and top-k values.

## Done when
All question types are scored on dev for answer and citation, the three search methods are compared, tests
cover the SQL guard (including attempts to read `pii`, read the bank account and write), and CI passes.
