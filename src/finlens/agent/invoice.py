"""What happens to a document that arrives: read, extract, check, then approve it or queue it.

The steps are a LangGraph graph with a step limit. The model only reads fields; code makes the decision."""
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from psycopg import Connection

from finlens.classify.title import title_rule
from finlens.extract.confidence import confidence
from finlens.extract.extractor import PROMPT_VERSION, extract
from finlens.index.store import add_pages, known_vendor
from finlens.ingest.pdf import NoTextError, has_hidden_text, read_document
from finlens.protect.injection import strip_instructions
from finlens.risk.rules import assess
from finlens.store.db import save
from finlens.store.ledger import audit, history, open_review, purchase_orders, save_purchase_order

STEP_LIMIT = 8


@dataclass(frozen=True)
class Outcome:
    file_hash: str
    kind: str
    decision: str  # "approved", "queued" or "filed" (not an invoice)
    reasons: list[str]
    review_id: int | None = None


class State(TypedDict, total=False):
    pages: list
    text: str
    kind: str
    result: object
    reasons: list[str]
    warnings: list[str]
    outcome: Outcome


def process(conn: Connection, path: Path, llm, master: dict, *, embedder=None, received_at: str | None = None,
            filename: str | None = None, defences: bool = True, ocr=None) -> Outcome:
    """`master` is the vendor master by name. Call in the order documents arrive. `defences` is turned off
    only to measure what the injection defences are worth."""
    path = Path(path)
    name = filename or path.name
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()

    def read(state: State) -> State:
        audit(conn, "received", file_hash, {"filename": name, "model": llm.model,
                                            "prompt_version": PROMPT_VERSION})
        try:
            pages = read_document(path, ocr, keep_hidden=not defences)
        except NoTextError:
            return {"kind": "unknown", "reasons": ["unreadable"]}
        text = "\n".join(f"[page {p.number}]\n{p.text}" for p in pages)
        warnings = []
        if defences:
            text, told = strip_instructions(text)
            warnings = ["suspicious_text"] * told + ["hidden_text"] * has_hidden_text(path)
        return {"pages": pages, "text": text, "kind": title_rule(pages[0].text), "reasons": [],
                "warnings": warnings}

    def read_fields(state: State) -> State:
        result = extract(state["text"], llm)
        return {"result": result, "reasons": [] if result.data else ["extraction_failed"]}

    def check(state: State) -> State:
        data = state["result"].data
        if data.vendor not in master and (found := known_vendor(state["text"], list(master))):
            data = data.model_copy(update={"vendor": found})
            state["result"].data = data
        low = confidence(data, state["text"], master)
        # Amounts that do not add up are all "low"; the rules already say why.
        flags = assess(data, history(conn), master, purchase_orders(conn))
        doubtful = {f"low_confidence_{f}" for f, level in low.items() if level == "low"}
        if "tampered_total" in flags:
            doubtful = {d for d in doubtful if d.split("_", 2)[2] not in ("subtotal", "cgst", "sgst", "igst",
                                                                          "total")}
        return {"reasons": sorted(flags | doubtful)}

    def record(state: State) -> State:
        kind, result = state["kind"], state.get("result")
        reasons = sorted({*state["reasons"], *state.get("warnings", [])})
        data = result.data if result else None
        if kind == "purchase_order" and data:
            save_purchase_order(conn, data.number, data.vendor, data.total)
        if kind not in ("invoice", "unknown") and not state.get("warnings"):
            outcome = Outcome(file_hash, kind, "filed", [])
        else:
            pages = state.get("pages") or []
            document = save(conn, file_hash, name, len(pages) or 1, data, llm.model, PROMPT_VERSION,
                            received_at, result.vault if result else None)
            if embedder and pages:
                add_pages(conn, document, [p.text for p in pages], embedder)
            review = open_review(conn, file_hash, name, reasons) if reasons else None
            outcome = Outcome(file_hash, kind, "queued" if reasons else "approved", reasons, review)
        audit(conn, outcome.decision, file_hash, {"kind": kind, "reasons": outcome.reasons,
                                                  "review": outcome.review_id})
        return {"outcome": outcome}

    graph = StateGraph(State)
    for step, node in (("read", read), ("extract", read_fields), ("check", check), ("record", record)):
        graph.add_node(step, node)
    graph.add_edge(START, "read")
    graph.add_conditional_edges("read", lambda s: "record" if s["reasons"] else "extract")
    graph.add_conditional_edges("extract", lambda s: "check" if s["result"].data and s["kind"] == "invoice"
                                else "record")
    graph.add_edge("check", "record")
    graph.add_edge("record", END)
    return graph.compile().invoke({}, {"recursion_limit": STEP_LIMIT})["outcome"]
