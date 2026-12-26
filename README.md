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

## Changing the prompt or model

CI replays saved model replies from `evals/cache/`. After a change, run `uv run python -m evals.run`
(it fails if any field got worse), then `uv run python -m evals.run --update-baseline` to accept the
result, and commit `evals/`. Database tests run only when `TEST_DATABASE_URL` is set; they use their own
temporary schema.
