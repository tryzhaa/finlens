# FinLens

Reads invoices, checks them, approves the clean ones, queues the rest for a person, and answers questions
with a page citation. A portfolio project on synthetic data only.

![The exception queue](docs/demo/queue.png)

[30-second demo video](docs/demo/demo.webm) · [model card and risk note](docs/model-card.md) ·
[design](docs/design.md) · [what failed and what changed](docs/decisions.md)

## How it works

```mermaid
flowchart LR
    U[PDF] --> R[read text, or OCR a scan]
    R --> M[mask personal details]
    M --> X[model reads the fields]
    X --> C{code checks: sums, GST, vendor master,<br/>earlier invoices, purchase order}
    C -->|all pass| A[approved]
    C -->|anything else| Q[queue for a person]
    R --> I[(masked pages)]
    Qn[question] --> T{stored field or page text?}
    T -->|field| S[model writes SQL, read-only login]
    T -->|page| I
    S --> N[answer with citation, or not found]
    I --> N
    A --> L[(append-only audit log)]
    Q --> L
    N --> L
```

The model reads and searches. Code decides what is approved.

## Results

| Measure | Dev, current code | Test (frozen, run once, earlier code) |
|---|---|---|
| Field accuracy | 99.2% | 99.2% |
| Planted errors queued | 100% (67 of 67) | 100% (68 of 68) |
| Clean invoices queued | 11.5% | 6.2% |
| Approved without a person | 38.7% | 38.8% |
| Planted errors among approved | 0% | 0% |
| Questions answered correctly | 92% | 78% |
| Citations correct | 88% | 72% |

The test column was measured at commit 54f51ec. A code review then found ways to get bad invoices approved that
none of these numbers showed, and they were fixed. The test split has been seen, so it was not run again.

"Planted errors" means the nine error types the generator writes, checked by rules written from the same
definitions, on the same layouts in dev and test. It says nothing about fraud of other kinds. **These are
optimistic.**

## Run it

```bash
uv sync
uv run python data/make_data.py        # make the invoices
ollama pull qwen2:7b                   # once
uv run python -m evals.run             # read the dev invoices and score them
uv run pytest
```

To also store the results in Postgres:

```bash
docker compose up -d
DATABASE_URL=postgresql://postgres:finlens@localhost:5432/postgres uv run python -m evals.run
```

## Privacy and checks

Personal details are replaced with placeholders before the model sees the text. Each invoice is then checked
for sums, dates, tax ID, currency and tax type. Scores are in `evals/protect.md`:

```bash
uv run python -m evals.run --replay && uv run python -m evals.protect
```

## Own models

A field tagger and a document classifier trained on the `train` layouts, compared on `dev` in
`evals/models.md`. The pipeline does not use them yet. Training downloads DistilBERT on first use.

```bash
uv run python -m evals.run --replay
uv run --group train python -m training.report
```

## Ask questions

Stored fields are answered with SQL, run by a login that cannot read personal data or change invoices. Questions about
what is printed on an invoice search its masked pages. Every answer cites a file and page, or says not found.
Scores are in `evals/ask.md`. The scorer drops and rebuilds the schema `ask_eval`.

```bash
docker compose up -d
ollama pull nomic-embed-text           # once
DATABASE_URL=postgresql://postgres:finlens@localhost:5432/postgres uv run python -m evals.ask
```

If port 5432 is taken, start with `FINLENS_DB_PORT=5433 docker compose up -d` and use 5433 in the URL.
Add `--replay --check` to use saved replies, as CI does.

## Check and approve

Each arriving invoice is read, checked against the vendor master, earlier invoices and its purchase order, then
approved or put in a queue for a person. Every step goes to an append-only audit log. Scores are in `evals/risk.md`.

```bash
DATABASE_URL=postgresql://postgres:finlens@localhost:5432/postgres uv run python -m evals.risk
```

## Run the app

The web page uploads documents, answers questions, works the queue and shows the audit log.
It needs Ollama running on your machine with `qwen2:7b` and `nomic-embed-text`.

```bash
FINLENS_USERS="you:choose-a-password,colleague:another-password" docker compose --profile app up -d --build
```

Open http://localhost:8501. Nobody can decide on their own upload, and an uploaded purchase order counts only
once someone approves it, so two logins are needed. To start with something in the queue, seed an empty database first:
`DATABASE_URL=postgresql://postgres:finlens@localhost:5432/postgres uv run python -m scripts.seed_demo`.
Deploying it is described in [deploy/README.md](deploy/README.md).

Every model call is logged with its time, tokens and cost in `var/trace.jsonl`, and sent to Langfuse if its
keys are set (`uv sync --group tracing`). `FINLENS_DAILY_CAP_USD` stops hosted calls when a day's budget is used.

## Prompt injection

Invoices are untrusted. Text a person would not see (covered, faint, tiny, the colour of its background) is
dropped and reported, as are annotations, pictures on a text page and lines that address a model. Each page is
also rendered and read with OCR, and an invoice is queued when its figures or currency differ from the text
layer. These are filters, not proofs. Code makes the approval decision. In `evals/injection.md`, 36 attacks
(94% succeed undefended) succeed 14% of the time with the defences on; all of those left are visible text.
48 more are stopped by code checks alone.

## Changing the prompt or model

CI replays saved model replies from `evals/cache/`. After a change, run `uv run python -m evals.run`
(it fails if any field got worse), then `uv run python -m evals.run --update-baseline` to accept the
result, and commit `evals/`. Database tests run only when `TEST_DATABASE_URL` is set; they use their own
temporary schema.
