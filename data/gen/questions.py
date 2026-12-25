"""Questions and answers, computed from the records. Rules are in docs/labeling.md."""
import random
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from .errors import violations

_MONTHS = ["January", "February", "March", "April", "May", "June"]
_LOOKUPS = [("What is the total on invoice {}?", "total"),
            ("Which vendor issued invoice {}?", "vendor"),
            ("When is invoice {} due (YYYY-MM-DD)?", "due_date"),
            ("What vendor GSTIN is printed on invoice {}?", "vendor_gstin")]
_RISKS = {
    "duplicate": "Which invoice number from {} in {} 2026 was received more than once?",
    "missing_tax_id": "Which invoice from {} in {} 2026 has no vendor GSTIN?",
    "due_before_issue": "Which invoice from {} in {} 2026 is due before it was issued?",
    "tampered_total": "Which invoice from {} in {} 2026 has a total that does not add up?",
}
_ABSENT = ["What discount was given on invoice {}?", "What is the SWIFT code on invoice {}?",
           "What vehicle number is on invoice {}?", "What warranty period does invoice {} state?"]


def _month(doc: dict) -> str:
    return _MONTHS[date.fromisoformat(doc["issue_date"]).month - 1]


def _source(doc: dict, field: str) -> dict:
    return {"file": doc["file"], "page": doc["field_pages"][field]}


def _question(text, kind, answer, sources, split) -> dict:
    return {"question": text, "type": kind, "answer": answer, "sources": sources, "split": split}


MIX = {"lookup": 20, "sum": 10, "count": 8, "max": 6, "risk": 8, "not_found": 8}


def check_mix(questions: list[dict]) -> None:
    """Refuse to write a question set that is short or lopsided."""
    types = Counter(q["type"] for q in questions)
    splits = Counter(q["split"] for q in questions)
    if types != MIX or splits != {"dev": 30, "test": 30}:
        raise ValueError(f"wrong question mix: {dict(types)}, {dict(splits)}")


def build_questions(docs: list[dict], seed: int) -> list[dict]:
    rng = random.Random(seed + 2)
    invoices = [d for d in docs if d["doc_type"] == "invoice"]
    numbers = Counter(d["number"] for d in invoices)
    clean = {s: [d for d in invoices if d["split"] == s and not d["planted_errors"]
                 and numbers[d["number"]] == 1] for s in ("dev", "test")}
    out = []

    # Lookups: 10 per split, two of them totals on the second page of a long invoice.
    for split, pool in clean.items():
        long = rng.sample([d for d in pool if d["pages"] > 1], 2)
        short = rng.sample([d for d in pool if d["pages"] == 1], 8)
        for n, doc in enumerate(long + short):
            text, field = _LOOKUPS[0] if n < 2 else _LOOKUPS[n % 4]
            out.append(_question(text.format(doc["number"]), "lookup", doc[field],
                                 [_source(doc, field)], split))

    groups = defaultdict(list)
    for d in invoices:
        groups[d["vendor"], _month(d)].append(d)
    keys = sorted(groups)
    rng.shuffle(keys)

    def unique(docs_):
        return list({d["number"]: d for d in docs_}.values())

    def pick(count, usable):
        chosen = [k for k in keys if usable(groups[k])][:count]
        for k in chosen:
            keys.remove(k)  # each vendor-month is asked about once
        return chosen

    def split_of(group):
        return next((d["split"] for d in group if d["split"] != "train"), None)

    def inr(docs_):
        return [d for d in docs_ if d["currency"] == "INR"]

    def pick_split(count, usable):
        """Half from dev months and half from test months."""
        for split in ("dev", "test"):
            for key in pick(count // 2, lambda g, s=split: split_of(g) == s and usable(g)):
                yield (*key, split)

    for vendor, month, split in pick_split(10, lambda g: len(unique(inr(g))) >= 2):
        docs_ = inr(groups[vendor, month])
        total = sum(Decimal(d["total"]) for d in unique(docs_))
        out.append(_question(
            f"Across invoices only, what is the total INR amount billed by {vendor} in {month} 2026, "
            "counting exact duplicate copies once?",
            "sum", str(total), [_source(d, "total") for d in docs_], split))

    for vendor, month, split in pick_split(8, lambda g: len(unique(g)) >= 2):
        docs_ = groups[vendor, month]
        out.append(_question(
            f"How many invoices did {vendor} issue in {month} 2026, counting exact duplicate copies once?",
            "count", len(unique(docs_)), [_source(d, "number") for d in docs_], split))

    def clear_winner(g):
        totals = sorted((Decimal(d["total"]) for d in unique(inr(g))), reverse=True)
        return len(totals) >= 2 and totals[0] > totals[1]

    for vendor, month, split in pick_split(6, clear_winner):
        docs_ = inr(groups[vendor, month])
        best = max(docs_, key=lambda d: Decimal(d["total"]))
        out.append(_question(f"Which INR invoice from {vendor} in {month} 2026 has the largest total?",
                             "max", best["number"], [_source(d, "total") for d in docs_], split))

    # Risk: only where exactly one invoice number in that vendor-month breaks the rule.
    broken = {d["id"]: violations(d, invoices[:n]) for n, d in enumerate(invoices)}
    made = Counter()
    for vendor, month in list(keys):
        for error, text in _RISKS.items():
            hits = [d for d in groups[vendor, month] if error in broken[d["id"]]]
            if len({d["number"] for d in hits}) != 1:
                continue
            if error == "duplicate":
                hits = [d for d in groups[vendor, month] if d["number"] == hits[0]["number"]]
            split = hits[0]["split"]
            if split == "train" or made[split] == 4 or made[error] == 3:
                continue
            made[split] += 1
            made[error] += 1
            field = {"missing_tax_id": "number", "duplicate": "number",
                     "due_before_issue": "due_date", "tampered_total": "total"}[error]
            out.append(_question(text.format(vendor, month), "risk", hits[0]["number"],
                                 [_source(d, field) for d in hits], split))
            break

    asked = {split: rng.sample(clean[split], 4) for split in ("dev", "test")}
    for n in range(8):
        split = ("dev", "test")[n % 2]
        doc = asked[split][n // 2]
        out.append(_question(_ABSENT[n % 4].format(doc["number"]), "not_found", "not found", [], split))

    check_mix(out)
    return [{"id": f"q{n:02d}", **q} for n, q in enumerate(out, 1)]
