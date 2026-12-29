# FinLens

An assistant that reads invoices, checks them and answers questions about them. Work in progress: see
[docs/design.md](docs/design.md) for the plan and [evals/results.md](evals/results.md) for scores.
All data is synthetic.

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

## Changing the prompt or model

CI replays saved model replies from `evals/cache/`. After a change, run `uv run python -m evals.run`
(it fails if any field got worse), then `uv run python -m evals.run --update-baseline` to accept the
result, and commit `evals/`. Database tests run only when `TEST_DATABASE_URL` is set; they use their own
temporary schema.
