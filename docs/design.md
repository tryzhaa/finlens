# FinLens v1: design and 8-week plan

## Context
FinLens is a portfolio project meant to get an AI engineering job at a finance company. It is an agentic assistant for invoices: mask, extract, classify, index, answer with citations, do arithmetic in SQL, flag risk, and measure all of it.

- **Constraints:** solo, 20+ hours a week, no custom models built yet.
- **Today:** `data/make_data.py` creates 20 synthetic GST invoices with planted errors, `ground_truth.json` and 10 questions. There is no application code.
- **Outcome:** a live demo, a results table with honest numbers, and a README, by **21 Feb 2027**.

## Approach
**Eval first, thin slice first.** By the end of week 2 a plain LLM baseline runs end to end and is scored. Every later part replaces or extends a piece of it and has to beat a number.

- Rejected: building stage by stage in pipeline order (nothing is measurable until week 6).
- Rejected: building the custom models first (no pipeline or baseline to judge them by).

## Changes to the spec

| Change | Why |
|---|---|
| Decide what gets masked. Keep business identifiers (vendor name, vendor GSTIN). Tokenize personal ones (phone, email, standalone PAN, Aadhaar, UPI, bank account), with the originals in a restricted table | Masking everything breaks "what is this vendor's GSTIN?". A GSTIN also contains a PAN, so a naive PAN recognizer corrupts it |
| Split train and test by **invoice template**, not by document | Otherwise the NER and classifier memorise layouts and score near 100% |
| Grow the data: 6+ templates, scanned/noisy pages, multi-page invoices, 300+ distractor invoices, 15+ cases per error type | 20 one-page, one-layout invoices make extraction, retrieval and page citations trivial; one case per error gives no real catch rate |
| Classifier classes: invoice, purchase order, credit note, receipt | With invoices only, there is nothing to classify |
| Cut own embeddings and translator from v1 | No models exist yet; classifier and NER are enough to show the skill |
| One modular app (API + Postgres + UI), not one service per component | Less plumbing for one person, same design shown in the code |
| pgvector instead of Qdrant | One database to run and deploy |
| CI replays cached LLM responses; live eval is run by hand before merging prompt or model changes | Free, fast, repeatable |
| `NUMERIC` / `Decimal` for money | The generator currently uses floats |

## What makes it better for a finance job
In order of value:

1. **Straight-through rate:** the share of invoices auto-approved, and the error rate among those. This is the headline metric.
2. **Exception queue:** flagged invoices go to a reviewer who approves or rejects. This is the human-approval gate.
3. **Append-only audit log:** document hash, model and prompt versions, tool calls, SQL, decision, reviewer.
4. **GST checks:** GSTIN format and check digit, CGST+SGST for same-state vs IGST for interstate, line arithmetic.
5. **Payment-fraud checks:** bank account differs from the vendor master; near-duplicates (changed invoice number, same vendor, amount and date).
6. **PO matching:** invoice against purchase order (quantity, price).
7. **Model card and risk note:** intended use, limits, failure modes, monitoring. Relate it to RBI's FREE-AI report (Aug 2025) and India's DPDP Rules (main obligations from May 2027). Claim alignment in design only, never compliance.

Evals, RAG and agents appear in nearly all of a small sample of 2026 bank and fintech postings; human approval and auditability recur. Finish those before adding anything.

## Stack
Python 3.12 with `uv`, FastAPI, Postgres + pgvector, Pydantic, PyMuPDF/pdfplumber, Tesseract (scans), Presidio, spaCy, PyTorch, Hugging Face, LangGraph, Langfuse, Streamlit, Docker Compose, GitHub Actions, AWS. LLM behind one small interface: Ollama for local work, one cheap hosted model for eval and demo.

```
finlens/
  data/            (exists) generator, ground truth, questions
  src/finlens/     ingest/ protect/ extract/ classify/ index/ ask/ sql/ agent/ risk/ audit/ api/
  evals/           golden set, runners, cached responses, results.md
  ui/  tests/  docs/  docker-compose.yml  .github/workflows/
```

Reuse from `~/code/malrag/src` (copy in, keep its tests):
- `retrieval/bm25.py` (`BM25Retriever`), `retrieval/hybrid.py` (`rrf`)
- `eval/retrieval_metrics.py` (`recall_at_k`, `mrr_at_10`)
- `eval/stats_tests.py` (`bootstrap_ci`, `paired_bootstrap_p`)
- `runlog.py` (`start_run`)

## Week by week (about 20 h each)

| Week | Build | Done when |
|---|---|---|
| **1** (28 Dec) Foundation and data | Own git repo, `uv` project, CI running tests. Extend `make_data.py`: valid fictitious GSTIN check digits, `Decimal`, templates, IGST, scans, multi-page, vendor master, POs and other doc types, more errors. 50+ questions on 30+ documents, split dev and frozen test | Generator is reproducible and its `check()` passes; labeling rules written |
| **2** (4 Jan) Thin slice and evals | PDF parsing with page numbers, LLM extraction into Pydantic with one retry, Postgres schema, eval runner for field accuracy | One command ingests and scores; first row in `results.md` |
| **3** (11 Jan) Protect and validate | Presidio with Indian recognizers, masking policy, arithmetic, date and GST validators, per-field confidence, unit tests | Masking recall and false-mask rate reported |
| **4** (18 Jan) Own models | Train spaCy NER and a small PyTorch classifier. Baselines: transformer NER, fine-tuned HF encoder. Also compare NER with LLM extraction per field | Comparison table on held-out templates, with confidence intervals |
| **5** (25 Jan) Ask and calculate | Chunking, BM25 + pgvector with entity filters, citations, "not found". Read-only SQL: separate DB role, single `SELECT`, table allow-list, timeout, log. Numbers in answers are filled from SQL results | All question types scored: answer, citation, not-found, numeric |
| **6** (1 Feb) Risk and agent | Risk rules, PO match, LangGraph agent (extract, retrieve, SQL, refuse) with step limit, exception queue, audit log | Catch rate, false-flag rate and straight-through rate reported |
| **7** (8 Feb) Security, tracing, deploy | Injection suite (visible, hidden text, poisoned tables) before and after defences. Langfuse cost and latency. Docker Compose, AWS deploy with login, rate limit, LLM spend cap, budget alarm | Public demo on synthetic data; attack success before and after |
| **8** (15 Feb) Prove and present | Frozen test run, fix top three failures, optional reranker, README with diagram and results, model card, 30-second demo | Definition of done in spec §10 all checked |

**Weekly habit:** add one row to `results.md` and one paragraph to `docs/decisions.md` (what failed, what changed). These become your interview stories.

**If you fall behind, cut in this order:** reranker, PO matching, MCP, public-dataset (SROIE/CORD) evaluation. Never cut evals, citations, SQL guard, audit log or README.

**After v1:** bank statements and reconciliation first (most relevant to finance), then annual reports, MCP server, Malayalam translation.

## Cautions
- **Git:** `finlens` currently sits inside a repository rooted at your home folder. Run `git init` inside `finlens` before anything else, so a commit can't pick up personal files or keys.
- **Commits:** only when you ask.
- **AWS:** new accounts get credits, not the old 750 free EC2 hours, and the free plan ends within 6 months. Create the account in week 7 and check memory needs, as local models may not fit a small instance.
- **Data:** synthetic or public only. Check SROIE and CORD licences; they are receipts, not Indian GST invoices, so report them separately.
- **Metrics:** synthetic-data scores are optimistic. Say so in the README.

## Verification
- `uv run pytest` passes (validators, SQL guard, masking).
- `docker compose up`, then upload an invoice in the UI: it is masked, extracted, classified and indexed; a question returns a page citation; a sum shows its SQL; a tampered invoice lands in the queue; the audit log records each step.
- `uv run python -m evals.run` reproduces `results.md`; CI fails on a deliberately broken validator.
- The demo link works from a signed-out browser with the demo login.

## Sources
- [JPMorgan and other 2026 postings (aggregator)](https://zapply.jobs/jobs/319dd93b-8f23-4e2d-a0db-e17d32f75f51/), [BMO Finance AI role](https://zapply.jobs/jobs/16db5adc-80ca-4583-92a8-a5498b00e030/), [Experis AI Engineer](https://www.experis.com/en/job/404406/ai-engineer)
- [RBI FREE-AI report](https://rbi.org.in/Scripts/PublicationReportDetails.aspx?ID=1306)
- [DPDP Rules timeline](https://www.azbpartners.com/bank/indias-digital-personal-data-protection-act-phased-rollout-and-key-compliance-milestones/)
- [AWS Free Tier FAQs](https://aws.amazon.com/free/faqs/)
