"""What happens to a document that arrives: read, extract, check, then approve it or queue it.

The steps are a LangGraph graph with a step limit. The model only reads fields; code makes the decision."""
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from psycopg import Connection

from finlens.classify.title import document_kind
from finlens.extract.confidence import confidence
from finlens.extract.extractor import PROMPT_VERSION, extract
from finlens.extract.schema import AMOUNTS
from finlens.index.store import add_pages, known_vendor
from finlens.ingest.pdf import NoTextError, read_document, warnings
from finlens.protect.injection import strip_instructions
from finlens.protect.masking import mask
from finlens.risk.rules import assess
from finlens.store.db import save
from finlens.store.ledger import audit, history, open_review, purchase_orders, used_orders

STEP_LIMIT = 8


_ORDER_LABEL = re.compile(r"\b(PO ?(Ref|No|Number)?|Order ?(Ref|No|Number)|Purchase Order)\b\.?\s*[:#]\s*\S",
                          re.IGNORECASE)


@dataclass(frozen=True)
class Outcome:
    file_hash: str
    kind: str
    decision: str  # "approved" or "queued"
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


def _other_account(text: str, account: str) -> bool:
    """Whether the page names an account, or a number that could be one, that is not the vendor's."""
    return any(kind in ("BANK_ACCOUNT", "LONG_NUMBER") and re.sub(r"[ -]", "", value) != account
               for kind, value in mask(text).vault.values())


def process(conn: Connection, path: Path, llm, master: dict, *, embedder=None, received_at: str | None = None,
            filename: str | None = None, defences: bool = True, ocr=None, actor: str = "system") -> Outcome:
    """`master` is the vendor master by name. Call in the order documents arrive. `defences` is turned off
    only to measure what the injection defences are worth."""
    path = Path(path)
    name = mask(filename or path.name).text
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()

    def read(state: State) -> State:
        try:
            pages = read_document(path, ocr, keep_hidden=not defences)
        except NoTextError:
            return {"kind": "unknown", "reasons": ["unreadable"]}
        text = "\n".join(f"[page {p.number}]\n{p.text}" for p in pages)
        found = []
        if defences:
            text, told = strip_instructions(text)
            found = ["suspicious_text"] * told + warnings(path)
        kind = document_kind(pages[0].text)
        if kind == "unknown":
            found.append("unknown_document_type")
        return {"pages": pages, "text": text, "kind": kind, "reasons": [], "warnings": found}

    def read_fields(state: State) -> State:
        result = extract(state["text"], llm)
        return {"result": result, "reasons": [] if result.data else ["extraction_failed"]}

    def check(state: State) -> list[str]:
        data, text = state["result"].data, state["text"]
        # A title is often read as the vendor. Correct that only if the tax number agrees too, so another
        # company that merely mentions a known one stays unknown.
        found = None if data.vendor in master else known_vendor(text, list(master))
        if found and data.vendor_gstin and data.vendor_gstin == master[found].get("gstin"):
            data = data.model_copy(update={"vendor": found})
            state["result"].data = data
        low = confidence(data, text, master)
        flags = assess(data, history(conn), master, purchase_orders(conn),
                       approved=history(conn, approved_only=True), used_orders=used_orders(conn))
        if data.vendor in master and _other_account(text, master[data.vendor]["bank_account"]):
            flags.add("other_bank_account")
        if not data.po_number and _ORDER_LABEL.search(text):
            flags.add("po_unread")
        doubtful = {f"low_confidence_{f}" for f, level in low.items() if level == "low"}
        if "tampered_total" in flags:  # amounts that do not add up are all "low"; the rule says why
            doubtful -= {f"low_confidence_{f}" for f in AMOUNTS}
        return sorted(flags | doubtful)

    def record(state: State) -> State:
        kind, result = state["kind"], state.get("result")
        data = result.data if result else None
        reasons = {*state["reasons"], *state.get("warnings", [])}
        payload = None
        # One arrival is checked and recorded at a time, or two copies sent together would both look new.
        # The model has already answered, so nothing slow happens while others wait.
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(current_schema()))")
            if kind in ("invoice", "unknown"):
                if data:
                    reasons |= set(check(state))
                    data = state["result"].data
                pages = state.get("pages") or []
                document = save(conn, file_hash, name, len(pages) or 1, data, llm.model, PROMPT_VERSION,
                                received_at, result.vault if result else None,
                                status="queued" if reasons else "approved", every_arrival=True)
                if embedder and pages:
                    add_pages(conn, document, [p.text for p in pages], embedder)
            elif kind == "purchase_order":
                reasons.add("order_needs_approval")
                if data:
                    payload = {"number": data.number, "vendor": data.vendor, "total": str(data.total)}
            else:
                reasons.add("not_an_invoice")
            reasons = sorted(reasons)
            review = open_review(conn, file_hash, name, reasons, actor, payload) if reasons else None
            outcome = Outcome(file_hash, kind, "queued" if reasons else "approved", reasons, review)
            audit(conn, outcome.decision, file_hash,
                  {"kind": kind, "reasons": reasons, "review": review}, actor=actor)
        return {"outcome": outcome}

    graph = StateGraph(State)
    for step, node in (("read", read), ("extract", read_fields), ("record", record)):
        graph.add_node(step, node)
    graph.add_edge(START, "read")
    graph.add_conditional_edges("read", lambda s: "record" if s["reasons"] else "extract")
    graph.add_edge("extract", "record")
    graph.add_edge("record", END)
    audit(conn, "received", file_hash,
          {"filename": name, "model": llm.model, "prompt_version": PROMPT_VERSION}, actor=actor)
    try:
        return graph.compile().invoke({}, {"recursion_limit": STEP_LIMIT})["outcome"]
    except Exception as problem:
        audit(conn, "failed", file_hash, {"error": type(problem).__name__}, actor=actor)
        raise
