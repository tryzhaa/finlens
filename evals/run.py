"""Read the invoices, extract their fields and score them.

uv run python -m evals.run                      live, with the local model; fails if worse than the baseline
uv run python -m evals.run --replay --check     from saved replies, for CI
uv run python -m evals.run --update-baseline    accept this run as the new baseline
"""
import argparse
import hashlib
import json
import os
from datetime import date
from pathlib import Path

import pymupdf

from evals.metrics import check_regression, field_correct, summarise
from finlens.extract.confidence import confidence
from finlens.extract.extractor import PROMPT_VERSION, extract
from finlens.extract.llm import CachedLLM, OllamaLLM
from finlens.extract.schema import InvoiceFields
from finlens.ingest.ocr import CachedOCR, RapidOCREngine
from finlens.ingest.pdf import NoTextError, read_document
from finlens.validate.checks import check

ROOT = Path(__file__).parent.parent
DATA, EVALS = ROOT / "data", ROOT / "evals"
FIELDS = tuple(InvoiceFields.model_fields)
DEFAULT_MODEL = "qwen2:7b"


def pick_documents(docs: list[dict], split: str, limit: int | None, final: bool) -> list[dict]:
    if split == "test" and not final:
        raise SystemExit("The test split is held back until week 8. Pass --final to use it.")
    return [d for d in docs if d["doc_type"] == "invoice" and d["split"] == split][:limit]


def run(docs: list[dict], llm, conn=None, ocr=None) -> list[dict]:
    """One record per document: per-field correctness and what it cost."""
    master = {v["name"]: v["state"] for v in json.loads((DATA / "vendors.json").read_text())}
    records = []
    for n, gold in enumerate(docs, 1):
        path = DATA / "out" / "docs" / gold["file"]
        result, pages, reason = None, 0, None
        try:
            read = read_document(path, ocr)
        except NoTextError:
            reason = "scan"
            with pymupdf.open(path) as pdf:
                pages = pdf.page_count
        else:
            pages = len(read)
            text = "\n".join(f"[page {p.number}]\n{p.text}" for p in read)
            result = extract(text, llm)
            reason = None if result.data else "invalid"
        data = result.data if result else None
        correct = {f: bool(data) and field_correct(f, getattr(data, f), gold[f]) for f in FIELDS}
        flags = low = None
        if data:
            state = master.get(data.vendor) or (data.vendor_gstin or "")[:2] or None
            flags = sorted(check(data, state))
            low = [f for f, level in confidence(data, text, master).items() if level == "low"]
        records.append({
            "id": gold["id"], "failure": reason, "correct": correct, "flags": flags, "low": low,
            "seconds": result.seconds if result else 0.0,
            "tokens": result.input_tokens + result.output_tokens if result else 0,
        })
        if conn:
            from finlens.store.db import save
            save(conn, hashlib.sha256(path.read_bytes()).hexdigest(), path.name, pages, data,
                 llm.model, PROMPT_VERSION, gold["received_at"], result.vault if result else None)
        if n % 10 == 0:
            print(f"{n}/{len(docs)}", flush=True)
    return records


def results_row(split: str, model: str, records: list[dict]) -> tuple[str, dict]:
    summary = summarise([r["correct"] for r in records])
    with_text = [r["correct"] for r in records if r["failure"] != "scan"]
    text_only = summarise(with_text)["field_accuracy"] if with_text else 0.0
    scans = sum(r["failure"] == "scan" for r in records)
    invalid = sum(r["failure"] == "invalid" for r in records)
    read = len(records) - scans
    low, high = summary["ci"]
    row = (f"| {date.today()} | {split} | {model} | {PROMPT_VERSION} | {len(records)} | "
           f"{summary['field_accuracy']:.1%} ({low:.1%}-{high:.1%}) | {text_only:.1%} | "
           f"{summary['documents_all_correct']:.1%} | {scans} | {invalid} | "
           f"{sum(r['seconds'] for r in records) / max(read, 1):.1f} | "
           f"{sum(r['tokens'] for r in records) // max(read, 1)} |\n")
    return row, summary


HEADER = """# Results

Field accuracy over invoices, with a 95% interval. Rows with 0 scans were read with OCR; in earlier rows scans were not read and count as wrong.
Limits: synthetic documents, and the prompt was tuned on dev. Test uses the same layouts as dev (T5, T6),
so it measures new documents in familiar layouts, not unseen layouts.

| Date | Split | Model | Prompt | Docs | Field accuracy | Text PDFs only | All fields right | Scans | Invalid | s/doc | Tokens/doc |
|---|---|---|---|---|---|---|---|---|---|---|---|
"""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="dev", choices=["train", "dev", "test"])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--replay", action="store_true", help="use saved replies only")
    parser.add_argument("--check", action="store_true", help="require a comparison with the baseline")
    parser.add_argument("--update-baseline", action="store_true", help="accept this run as the baseline")
    parser.add_argument("--final", action="store_true", help="allow the test split")
    args = parser.parse_args(argv)
    comparable = args.split == "dev" and args.limit is None and args.model == DEFAULT_MODEL
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    if (args.check or args.update_baseline) and not comparable:
        parser.error(f"the baseline is for all dev documents with {DEFAULT_MODEL}")

    docs = pick_documents(json.loads((DATA / "ground_truth.json").read_text()), args.split, args.limit,
                          args.final)
    llm = CachedLLM(OllamaLLM(args.model), EVALS / "cache", replay_only=args.replay)
    conn = None
    if url := os.environ.get("DATABASE_URL"):
        import psycopg

        from finlens.store.db import init
        conn = psycopg.connect(url)
        init(conn)
    ocr = CachedOCR(RapidOCREngine(), EVALS / "cache", replay_only=args.replay)
    records = run(docs, llm, conn, ocr)
    if conn:
        conn.close()

    row, summary = results_row(args.split, args.model, records)
    (EVALS / "last_run.json").write_text(json.dumps(records, indent=1) + "\n")
    print(row)
    for name, value in summary["per_field"].items():
        print(f"  {name:14}{value:.1%}")
    if comparable:
        compare_or_update(summary, row, args)
    elif args.split == "test" and not args.replay:
        append_row(row)


def append_row(row: str) -> None:
    results = EVALS / "results.md"
    results.write_text((results.read_text() if results.exists() else HEADER) + row)


def compare_or_update(summary: dict, row: str, args) -> None:
    """Log live runs. The baseline moves only when asked, so a worse run cannot lower the bar."""
    baseline = EVALS / "baseline.json"
    if not args.replay:
        append_row(row)
    if args.update_baseline:
        keys = ("documents", "field_accuracy", "documents_all_correct", "per_field")
        baseline.write_text(json.dumps({k: summary[k] for k in keys}, indent=1) + "\n")
    elif baseline.exists():
        check_regression(summary, json.loads(baseline.read_text()))
    elif args.check:
        raise SystemExit("No baseline yet. Run with --update-baseline first.")


if __name__ == "__main__":
    main()
