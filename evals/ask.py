"""Answer the questions and score them.

DATABASE_URL=... uv run python -m evals.ask                    live, with the local models
DATABASE_URL=... uv run python -m evals.ask --replay --check   from saved replies and embeddings, for CI
DATABASE_URL=... uv run python -m evals.ask --update-baseline  accept this run as the new baseline

The schema `ask_eval` in that database is dropped and rebuilt on every run.
"""
import argparse
import hashlib
import json
import os
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import psycopg

from evals.metrics import summarise
from evals.run import DATA, DEFAULT_MODEL, EVALS, run
from finlens.ask.answer import Answer, Context, ask, first_receipt
from finlens.ask.filters import Filters, parse_filters
from finlens.ask.text_route import candidate_pages
from finlens.extract.llm import CachedLLM, OllamaLLM
from finlens.index.embed import CachedEmbedder, OllamaEmbedder
from finlens.index.search import rank
from finlens.index.store import add_pages, correct_vendor
from finlens.ingest.ocr import CachedOCR, RapidOCREngine
from finlens.ingest.pdf import NoTextError, read_document
from finlens.sql.run import connect_readonly, grant
from finlens.store.db import init

SCHEMA = "ask_eval"
METHODS = ("keyword", "vector", "hybrid")
BASELINE = EVALS / "ask_baseline.json"


def _same(wanted, got: str) -> bool:
    try:
        return Decimal(str(wanted)) == Decimal(got)
    except InvalidOperation:
        return str(wanted).casefold() == got.casefold()


def answer_correct(question: dict, answer: Answer) -> bool:
    if question["type"] == "not_found":
        return answer.value is None and not answer.sources
    if answer.value is None:
        return False
    if question["type"] == "line_item":
        got = answer.value if isinstance(answer.value, list) else [answer.value]
        return set(got) == set(question["answer"])
    return isinstance(answer.value, str) and _same(question["answer"], answer.value)


def citations_correct(question: dict, answer: Answer, copy_key: dict) -> bool:
    """File and page must match; the copies of an exact duplicate count as one file."""
    wanted = {(copy_key.get(s["file"], s["file"]), s["page"]) for s in question["sources"]}
    return wanted == {(copy_key.get(s.file, s.file), s.page) for s in answer.sources}


def recall_at_5(ranked: list, relevant: set) -> float:
    return len(set(ranked[:5]) & relevant) / len(relevant)


def mrr_at_10(ranked: list, relevant: set) -> float:
    return next((1 / n for n, item in enumerate(ranked[:10], 1) if item in relevant), 0.0)


def check_regression(now: dict, baseline: dict) -> None:
    worse = [f"{group} {name} {metric}"
             for group in ("types", "search")
             for name, scores in baseline[group].items()
             for metric, before in scores.items()
             if now[group].get(name, {}).get(metric, 0.0) < before - 0.001]
    if worse:
        raise SystemExit("Regression: " + ", ".join(worse))


def ingest(conn, docs: list[dict], llm, embedder, vendors: list[str], ocr=None) -> None:
    run(docs, llm, conn, ocr)
    for doc in docs:
        path = DATA / "out" / "docs" / doc["file"]
        try:
            pages = read_document(path, ocr)
        except NoTextError:
            continue
        (document,) = conn.execute("SELECT id FROM documents WHERE file_hash = %s",
                                   (hashlib.sha256(path.read_bytes()).hexdigest(),)).fetchone()
        add_pages(conn, document, [p.text for p in pages], embedder)
        correct_vendor(conn, document, vendors)


def search_scores(context: Context, questions: list[dict], copy_key: dict) -> dict:
    """recall@5 and MRR@10 per method, with all filters and with the month filter off."""
    scores: dict[str, list] = {}
    for q in (q for q in questions if q["type"] == "line_item"):
        filters = parse_filters(q["question"], context.vendors)
        relevant = {(copy_key[s["file"]], s["page"]) for s in q["sources"]}
        for setting, used in (("all filters", filters),
                              ("month off", Filters(filters.vendor, None, filters.number))):
            pool = candidate_pages(context.admin, used)
            for method in METHODS:
                ranked = [(copy_key[first_receipt(context.admin, p.document_id)], p.page)
                          for p in rank(q["question"], pool, context.embedder, method)]
                pair = (recall_at_5(ranked, relevant), mrr_at_10(ranked, relevant))
                for wording in ("all", q["wording"]):
                    scores.setdefault(f"{method} | {setting} | {wording}", []).append(pair)
    return {name: {"recall": sum(r for r, _ in pairs) / len(pairs),
                   "mrr": sum(m for _, m in pairs) / len(pairs)} for name, pairs in scores.items()}


def report(split: str, records: list[dict], search: dict) -> tuple[str, dict]:
    lines = [f"# Questions ({split})", "",
             (f"Run {date.today()} with {DEFAULT_MODEL} and nomic-embed-text. Synthetic documents and prompts "
              "tuned on dev, so optimistic. Intervals are 95% and wide: few questions per type."), "",
             "| Type | Questions | Answer correct | Citations correct |", "|---|---|---|---|"]
    types = {}
    for kind in [*dict.fromkeys(r["type"] for r in records), "all"]:
        group = [r for r in records if kind in ("all", r["type"])]
        cells, types[kind] = [], {}
        for metric in ("answer", "citations"):
            summary = summarise([{"ok": r[f"{metric}_ok"]} for r in group])
            low, high = summary["ci"]
            types[kind][metric] = summary["field_accuracy"]
            cells.append(f"{summary['field_accuracy']:.0%} ({low:.0%}-{high:.0%})")
        lines.append(f"| {kind} | {len(group)} | {cells[0]} | {cells[1]} |")
    note = ("recall@5 is the share of the right pages in the top five, so it cannot reach 100% when there "
            "are more than five.")
    lines += ["", "## Search on line-item questions", "", note, "", "| Method | Filters | Wording | recall@5 | MRR@10 |",
              "|---|---|---|---|---|"]
    lines += [f"| {name} | {s['recall']:.0%} | {s['mrr']:.2f} |" for name, s in search.items()]
    return "\n".join(lines) + "\n", {"types": types, "search": search}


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
    invoices = [d for d in docs if d["doc_type"] == "invoice" and d["split"] in ("train", args.split)]
    copy_key = {d["file"]: (d["vendor"], d["number"], d["issue_date"], d["total"]) for d in invoices}
    questions = [q for q in json.loads((DATA / "questions.json").read_text()) if q["split"] == args.split]
    vendors = [v["name"] for v in json.loads((DATA / "vendors.json").read_text())]
    llm = CachedLLM(OllamaLLM(DEFAULT_MODEL), EVALS / "cache", replay_only=args.replay)
    embedder = CachedEmbedder(OllamaEmbedder(), EVALS / "cache" / "embeddings", replay_only=args.replay)

    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        admin.execute(f"CREATE SCHEMA {SCHEMA}")
        admin.execute(f"SET search_path TO {SCHEMA}, public")
        init(admin)
        ocr = CachedOCR(RapidOCREngine(), EVALS / "cache", replay_only=args.replay)
        ingest(admin, invoices, llm, embedder, vendors, ocr)
        grant(admin, SCHEMA)
        log = Path(EVALS / "ask_sql.log")
        log.unlink(missing_ok=True)
        with connect_readonly(url, SCHEMA) as readonly:
            context = Context(admin, readonly, llm, embedder, vendors, log)
            records = []
            for q in questions:
                answer = ask(q["question"], context)
                records.append({"id": q["id"], "type": q["type"], "question": q["question"],
                                "route": answer.route, "expected": q["answer"], "got": answer.value,
                                "expected_sources": [[s["file"], s["page"]] for s in q["sources"]],
                                "sources": [[s.file, s.page] for s in answer.sources],
                                "answer_ok": answer_correct(q, answer),
                                "citations_ok": citations_correct(q, answer, copy_key)})
                print(q["id"], q["type"], answer.route, records[-1]["answer_ok"],
                      records[-1]["citations_ok"], flush=True)
            search = search_scores(context, questions, copy_key)

    text, scores = report(args.split, records, search)
    (EVALS / "ask_last_run.json").write_text(json.dumps(records, indent=1, default=str) + "\n")
    print(text)
    if not args.replay:
        (EVALS / ("ask.md" if args.split == "dev" else "ask_test.md")).write_text(text)
    if args.update_baseline:
        BASELINE.write_text(json.dumps(scores, indent=1) + "\n")
    elif args.split == "dev" and BASELINE.exists():
        check_regression(scores, json.loads(BASELINE.read_text()))
    elif args.check:
        raise SystemExit("No baseline yet. Run with --update-baseline first.")


if __name__ == "__main__":
    main()
