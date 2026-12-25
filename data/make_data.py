"""Make the synthetic documents, their ground truth and the test questions.

Run: uv run python data/make_data.py
Everything here is invented. Never add real people, companies or documents.
"""
import json
import random
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from gen.documents import build_clean
from gen.errors import plant, violations
from gen.questions import build_questions
from gen.render import render, scan
from gen.world import VENDORS

HERE = Path(__file__).parent
SCANNED = 40


def check(docs: list[dict]) -> None:
    """Every invoice must break exactly the rules planted in it, and no others."""
    invoices = [d for d in docs if d["doc_type"] == "invoice"]
    for n, doc in enumerate(invoices):
        found = violations(doc, invoices[:n])
        if found != set(doc["planted_errors"]):
            raise ValueError(f"{doc['id']}: planted {doc['planted_errors']}, found {sorted(found)}")


def main(seed: int = 7, out: Path = HERE) -> None:
    docs = plant(build_clean(seed), seed)
    check(docs)

    folder = out / "out" / "docs"
    folder.mkdir(parents=True, exist_ok=True)
    held_out = [d["id"] for d in docs if d["split"] != "train"]
    scanned = set(random.Random(seed + 3).sample(held_out, SCANNED))
    for n, doc in enumerate(docs):
        path = folder / doc["file"]
        doc["pages"] = render(doc, path)
        doc["scanned"] = doc["id"] in scanned
        if doc["scanned"]:
            scan(path, seed + n)
        first = dict.fromkeys(("number", "vendor", "vendor_gstin", "issue_date", "due_date"), 1)
        doc["field_pages"] = first | {"total": doc["pages"]}
        if not doc["vendor_gstin"]:
            doc["field_pages"]["vendor_gstin"] = None

    questions = build_questions(docs, seed)
    keys = ("name", "state", "gstin", "bank_account", "ifsc")
    master = [{k: v for k, v in asdict(vendor).items() if k in keys} for vendor in VENDORS]
    (out / "vendors.json").write_text(json.dumps(master, indent=2) + "\n")
    (out / "ground_truth.json").write_text(json.dumps(docs, indent=1) + "\n")
    (out / "questions.json").write_text(json.dumps(questions, indent=2) + "\n")
    counts = ", ".join(f"{n} {t}" for t, n in Counter(d["doc_type"] for d in docs).items())
    print(f"Wrote {len(docs)} documents ({counts}) and {len(questions)} questions to {out}")


if __name__ == "__main__":
    sys.exit(main())
