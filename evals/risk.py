"""Send the invoices through the agent in the order received and score what it approved and queued.

DATABASE_URL=... uv run python -m evals.risk                    live, with the local model
DATABASE_URL=... uv run python -m evals.risk --replay --check   from saved replies, for CI
DATABASE_URL=... uv run python -m evals.risk --update-baseline  accept this run as the new baseline

Purchase orders are loaded from ground truth, as records from the purchasing system: the agent does not
trust an uploaded order. Credit notes and receipts are sent through too, and none may be approved.

The 200 `train` invoices stand in for books already verified: they are loaded from ground truth, so the
history rules have something to compare against. The schema `risk_eval` is dropped and rebuilt.
"""
import argparse
import json
import os
from datetime import date
from decimal import Decimal

import psycopg

from evals.run import DATA, DEFAULT_MODEL, EVALS
from finlens.agent.invoice import process
from finlens.extract.llm import CachedLLM, OllamaLLM
from finlens.extract.schema import InvoiceFields
from finlens.ingest.ocr import CachedOCR, RapidOCREngine
from finlens.store.db import init, save
from finlens.store.ledger import save_purchase_order

SCHEMA = "risk_eval"
BASELINE = EVALS / "risk_baseline.json"
# 1: higher is better. -1: lower is better.
RATES = {"catch_rate": 1, "straight_through_rate": 1, "false_flag_rate": -1, "error_rate_approved": -1}


def summarise_risk(records: list[dict]) -> dict:
    """"named": the planted error is among the reasons. "held": the invoice was queued for any reason."""
    bad = [r for r in records if r["errors"]]
    clean = [r for r in records if not r["errors"]]
    approved = [r for r in records if r["decision"] == "approved"]

    def share(part, whole):
        return len(part) / len(whole) if whole else 0.0

    per_error = {}
    for error in sorted({e for r in bad for e in r["errors"]}):
        group = [r for r in bad if error in r["errors"]]
        per_error[error] = {
            "invoices": len(group),
            "named": share([r for r in group if error in r["reasons"]], group),
            "held": share([r for r in group if r["decision"] == "queued"], group)}
    return {
        "invoices": len(records), "bad": len(bad), "per_error": per_error,
        "catch_rate": share([r for r in bad if r["decision"] == "queued"], bad),
        "false_flag_rate": share([r for r in clean if r["decision"] == "queued"], clean),
        "straight_through_rate": share(approved, records),
        "error_rate_approved": share([r for r in approved if r["errors"]], approved),
    }


def check_regression(now: dict, baseline: dict) -> None:
    worse = [name for name, sign in RATES.items() if sign * (now[name] - baseline[name]) < -0.001]
    if worse:
        raise SystemExit("Regression: " + ", ".join(worse))


def load_ledger(conn, doc: dict) -> None:
    """An earlier invoice that is already on the books."""
    fields = InvoiceFields(**{name: doc[name] for name in InvoiceFields.model_fields})
    save(conn, f"ledger-{doc['id']}", doc["file"], doc["pages"], fields, "ledger", "-", doc["received_at"])


def run(conn, docs: list[dict], llm, split: str, ocr=None) -> list[dict]:
    """One record per invoice. A credit note or receipt gets one only if it was wrongly approved."""
    master = {v["name"]: v for v in json.loads((DATA / "vendors.json").read_text())}
    records = []
    for doc in sorted(docs, key=lambda d: (d["received_at"], d["id"])):
        if doc["split"] == "train" and doc["doc_type"] == "invoice":
            load_ledger(conn, doc)
        elif doc["split"] == split and doc["doc_type"] == "purchase_order":
            save_purchase_order(conn, doc["number"], doc["vendor"], Decimal(doc["total"]))
        elif doc["split"] == split:
            outcome = process(conn, DATA / "out" / "docs" / doc["file"], llm, master,
                              received_at=doc["received_at"], ocr=ocr)
            if doc["doc_type"] != "invoice":
                if outcome.decision == "approved":
                    raise SystemExit(f"{doc['id']} is a {doc['doc_type']} and was approved")
                continue
            records.append({"id": doc["id"], "errors": doc["planted_errors"], "scanned": doc["scanned"],
                            "decision": outcome.decision, "reasons": outcome.reasons})
            if len(records) % 20 == 0:
                print(f"{len(records)} invoices", flush=True)
    return records


def report(split: str, model: str, records: list[dict]) -> tuple[str, dict]:
    summary = summarise_risk(records)
    text_only = summarise_risk([r for r in records if not r["scanned"]])
    scans = sum(r["scanned"] for r in records)
    lines = [f"# Risk and approval ({split})", "",
             (f"Run {date.today()} with {model}. {summary['invoices']} invoices, {summary['bad']} with a "
              f"planted error, {scans} scanned. Synthetic data, and the rules follow the same definitions "
              "that planted the errors, so optimistic."), "",
             "| Measure | All | Text PDFs only |", "|---|---|---|"]
    for label, name in (("Catch rate (bad invoices queued)", "catch_rate"),
                        ("False-flag rate (clean invoices queued)", "false_flag_rate"),
                        ("Straight-through rate (approved without a person)", "straight_through_rate"),
                        ("Bad among approved", "error_rate_approved")):
        lines.append(f"| {label} | {summary[name]:.1%} | {text_only[name]:.1%} |")
    lines += ["", "| Planted error | Invoices | Named as the reason | Queued for any reason |",
              "|---|---|---|---|"]
    lines += [f"| {error} | {s['invoices']} | {s['named']:.0%} | {s['held']:.0%} |"
              for error, s in summary["per_error"].items()]
    return "\n".join(lines) + "\n", summary


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--replay", action="store_true", help="use saved replies only")
    parser.add_argument("--check", action="store_true", help="require a comparison with the baseline")
    parser.add_argument("--update-baseline", action="store_true", help="accept this run as the baseline")
    parser.add_argument("--final", action="store_true", help="allow the test split")
    args = parser.parse_args(argv)
    if args.split == "test" and not args.final:
        raise SystemExit("The test split is held back until week 8. Pass --final to use it.")
    if (args.check or args.update_baseline) and args.split != "dev":
        parser.error("the baseline is for dev")
    if not (url := os.environ.get("DATABASE_URL")):
        raise SystemExit("Set DATABASE_URL to a Postgres with pgvector, such as the docker compose one.")

    docs = json.loads((DATA / "ground_truth.json").read_text())
    llm = CachedLLM(OllamaLLM(DEFAULT_MODEL), EVALS / "cache", replay_only=args.replay)
    with psycopg.connect(url) as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        conn.execute(f"CREATE SCHEMA {SCHEMA}")
        conn.execute(f"SET search_path TO {SCHEMA}, public")
        conn.commit()
        init(conn)
        ocr = CachedOCR(RapidOCREngine(), EVALS / "cache", replay_only=args.replay)
        records = run(conn, docs, llm, args.split, ocr)

    text, summary = report(args.split, DEFAULT_MODEL, records)
    (EVALS / "risk_last_run.json").write_text(json.dumps(records, indent=1) + "\n")
    print(text)
    if args.split == "test":
        (EVALS / "risk_test.md").write_text(text)
        return
    if args.update_baseline:
        BASELINE.write_text(json.dumps({name: summary[name] for name in RATES}, indent=1) + "\n")
    elif BASELINE.exists():
        check_regression(summary, json.loads(BASELINE.read_text()))
    elif args.check:
        raise SystemExit("No baseline yet. Run with --update-baseline first.")
    if not args.replay:
        (EVALS / "risk.md").write_text(text)


if __name__ == "__main__":
    main()
