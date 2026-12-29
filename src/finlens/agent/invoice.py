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
from finlens.index.store import embed_pages, known_vendor, store_pages
from finlens.ingest.pdf import NoTextError, differs, has_text_layer, read_document, warnings
from finlens.protect.injection import strip_instructions
from finlens.protect.masking import LABELLED_NUMBER, mask
from finlens.risk.rules import assess
from finlens.store.db import save
from finlens.store.ledger import audit, history, open_review, purchase_orders, used_orders

STEP_LIMIT = 8


# An order number is printed: a label, then something with a digit in it. "P.O. Box 1" has none.
_ORDER_LABEL = re.compile(r"\b(P\.? ?O\.?|Purchase Order|Order)(?![A-Za-z])[ \t]*(Ref(erence)?|No|Number)?\.?"
                          r"[ \t]*[:#]?[ \t]*(?=[A-Z/-]*[0-9])[A-Z0-9/-]{3,}", re.IGNORECASE)

_PAYMENT = re.compile(r"\b(bank|a/c|acct|account|pay|payable|payment|remit|remittance|transfer|upi|iban|ifsc|"
                      r"neft|rtgs|imps|beneficiary|swift)\b", re.IGNORECASE)
_INSTRUCTION = re.compile(r"\b(pay|remit|transfer|send|new|changed?|updated?|instead)\b", re.IGNORECASE)
# Dates and amounts, which are digits on a payment line that are not an account.
_NOT_ACCOUNTS = re.compile(r"(?<![\d.])(\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}|\d[\d,]*\.\d\d)(?!\.?\d)")
_DIGITS = re.compile(r"(?<![A-Za-z0-9])\d(?:[ ./-]{0,2}\d){7,}(?![A-Za-z0-9])")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}")


def payment_details(text: str, account: str) -> bool:
    """Whether the page asks to be paid anywhere but `account`: another labelled account, a UPI id in an
    instruction to pay, or on a line about paying, an IBAN or a long number however it is spaced. Numbers in
    words, and a bare "UPI: someone@bank", still pass."""
    for kind, value in mask(text).vault.values():
        if kind == "BANK_ACCOUNT" and re.sub(r"[ -]", "", value) != account:
            return True
    lines = text.split("\n")
    for n, line in enumerate(lines):
        # Invoices carry people's own UPI ids, so one counts only where the page asks for money to go there.
        if any(kind == "UPI" for kind, _ in mask(line).vault.values()) and _INSTRUCTION.search(
                " ".join(lines[max(n - 1, 0):n + 1])):
            return True
        if not _PAYMENT.search(line):
            continue
        if not any(c.isdigit() for c in line):  # a heading; the number is under it
            line = " ".join(lines[n:n + 2])
        line = _NOT_ACCOUNTS.sub(" | ", LABELLED_NUMBER.sub(" | ", line))
        if _IBAN.search(line) or any(re.sub(r"\D", "", found) != account for found in _DIGITS.findall(line)):
            return True
    return False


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
    shown: str  # what OCR reads on the rendered pages
    outcome: Outcome


def process(conn: Connection, path: Path, llm, master: dict, *, embedder=None, received_at: str | None = None,
            filename: str | None = None, defences: bool = True, ocr=None, actor: str = "system") -> Outcome:
    """`master` is the vendor master by name. Call in the order documents arrive. `defences` is turned off
    only to measure what the injection defences are worth."""
    path = Path(path)
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    given = filename or path.name
    hidden = mask(given.replace("_", " "))  # an underscore would hide where a number starts
    # The hash keeps masked names apart.
    name = f"{file_hash[:8]} {hidden.text}" if hidden.vault else given

    def read(state: State) -> State:
        try:
            pages = read_document(path, ocr, keep_hidden=not defences)
        except NoTextError:
            return {"kind": "unknown", "reasons": ["unreadable"]}
        text = "\n".join(f"[page {p.number}]\n{p.text}" for p in pages)
        found, shown = [], ""
        if defences:
            if ocr and has_text_layer(path):
                try:
                    shown = "\n".join(ocr.read(path))
                except NoTextError:
                    return {"kind": "unknown", "reasons": ["unreadable"]}
                if differs("\n".join(p.text for p in pages), shown):
                    found.append("text_differs_from_page")
            text, told = strip_instructions(text)
            found += ["suspicious_text"] * told + warnings(path)
        kind = document_kind(pages[0].text)
        if kind == "unknown":
            found.append("unknown_document_type")
        return {"pages": pages, "text": text, "kind": kind, "reasons": [], "warnings": found, "shown": shown}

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
        if data.vendor in master:
            account = master[data.vendor]["bank_account"]
            if payment_details(text, account) or payment_details(state.get("shown", ""), account):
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
        pages = state.get("pages") or []
        # The embedder can be slow, so it runs before the lock below.
        chunks = embed_pages([p.text for p in pages], embedder) if embedder and kind in ("invoice", "unknown") else None
        # One arrival is checked and recorded at a time, or two copies sent together would both look new.
        # The models have already answered, so nothing slow happens while others wait.
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(current_schema()))")
            if kind in ("invoice", "unknown"):
                if data:
                    reasons |= set(check(state))
                    data = state["result"].data
                document = save(conn, file_hash, name, len(pages) or 1, data, llm.model, PROMPT_VERSION,
                                received_at, result.vault if result else None,
                                status="queued" if reasons else "approved", every_arrival=True)
                if chunks:
                    store_pages(conn, document, chunks)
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
