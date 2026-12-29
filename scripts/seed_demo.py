"""Fill a database for the demo: earlier invoices as books, then a few dev documents through the agent.

DATABASE_URL=... uv run python -m scripts.seed_demo
Uses saved model replies where it can, so the queue has something in it straight away."""
import json
import os
from decimal import Decimal

import psycopg
from evals.risk import load_ledger
from evals.run import DATA, DEFAULT_MODEL, EVALS

from finlens.agent.invoice import process
from finlens.extract.llm import CachedLLM, OllamaLLM
from finlens.index.embed import CachedEmbedder, OllamaEmbedder
from finlens.ingest.ocr import CachedOCR, RapidOCREngine
from finlens.store.db import init
from finlens.store.ledger import save_purchase_order

# Two clean, a bank mismatch, a changed total, and a scan.
DEMO = ("INV0004", "INV0014", "INV0027", "INV0050")


def main() -> None:
    docs = json.loads((DATA / "ground_truth.json").read_text())
    master = {v["name"]: v for v in json.loads((DATA / "vendors.json").read_text())}
    llm = CachedLLM(OllamaLLM(DEFAULT_MODEL, os.environ.get("OLLAMA_URL", "http://localhost:11434")),
                    EVALS / "cache")
    embedder = CachedEmbedder(OllamaEmbedder(url=os.environ.get("OLLAMA_URL", "http://localhost:11434")),
                              EVALS / "cache")
    scan = next(d["id"] for d in docs if d["scanned"] and d["doc_type"] == "invoice" and d["split"] == "dev")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        init(conn)
        if conn.execute("SELECT 1 FROM receipts LIMIT 1").fetchone():
            raise SystemExit("This database already has documents. Seed an empty one.")
        for doc in sorted(docs, key=lambda d: (d["received_at"], d["id"])):
            if doc["doc_type"] == "invoice" and doc["split"] == "train":
                load_ledger(conn, doc)
        for doc in docs:  # purchase orders come from the purchasing system
            if doc["doc_type"] == "purchase_order" and doc["split"] == "dev":
                save_purchase_order(conn, doc["number"], doc["vendor"], Decimal(doc["total"]))
        for doc in (d for d in docs if d["id"] in (*DEMO, scan)):
            outcome = process(conn, DATA / "out" / "docs" / doc["file"], llm, master, embedder=embedder,
                              ocr=CachedOCR(RapidOCREngine(), EVALS / "cache"))
            print(doc["id"], outcome.decision, ", ".join(outcome.reasons))


if __name__ == "__main__":
    main()
