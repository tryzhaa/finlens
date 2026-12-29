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

# What each catalogue item might be called by someone who has not seen the invoice.
PARAPHRASES = {
    "A4 paper ream": "printing paper",
    "Gel pens box": "writing pens",
    "Notebook set": "notepads",
    "Office chair": "desk seating",
    "Side table": "small table",
    "Bookshelf": "shelving unit",
    "Cloud hosting": "web hosting",
    "Extra storage": "additional disk space",
    "Support plan": "technical help subscription",
    "Team lunch": "staff meal",
    "Snack box": "refreshments",
    "Workshop catering": "food for a training event",
    "Brochure pack": "printed leaflets",
    "Poster set": "wall posters",
    "Visiting cards": "business cards",
    "Local delivery": "courier drop-off",
    "Warehouse slot": "storage space rental",
    "Packing service": "parcel packaging",
    "LED panel": "ceiling light fixture",
    "Extension board": "power strip",
    "Ceiling fan": "overhead fan",
    "Deep cleaning": "thorough sanitising",
    "Window cleaning": "glass washing",
    "Pest control": "insect treatment",
    "Licence seat": "software user licence",
    "Training session": "staff coaching",
    "Setup fee": "installation charge",
    "CCTV camera": "surveillance camera",
    "Door sensor": "entry detector",
    "Service visit": "technician call-out",
    "Stage setup": "platform assembly",
    "Sound system": "audio equipment",
    "Lighting": "illumination",
    "Paint bucket": "tub of paint",
    "Tool kit": "set of hand tools",
    "Door handle": "door knob",
}


def _month(doc: dict) -> str:
    return _MONTHS[date.fromisoformat(doc["issue_date"]).month - 1]


def _source(doc: dict, field: str) -> dict:
    return {"file": doc["file"], "page": doc["field_pages"][field]}


def _question(text, kind, answer, sources, split) -> dict:
    return {"question": text, "type": kind, "answer": answer, "sources": sources, "split": split}


MIX = {"lookup": 20, "sum": 10, "count": 8, "max": 6, "risk": 8, "not_found": 8, "line_item": 20}


def check_mix(questions: list[dict]) -> None:
    """Refuse to write a question set that is short or lopsided."""
    types = Counter(q["type"] for q in questions)
    splits = Counter(q["split"] for q in questions)
    if types != MIX or splits != {"dev": 40, "test": 40}:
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

    out += _line_items(groups, split_of, random.Random(seed + 4))
    check_mix(out)
    return [{"id": f"q{n:02d}", **q} for n, q in enumerate(out, 1)]


def _line_items(groups: dict, split_of, rng: random.Random) -> list[dict]:
    """Which invoices of a vendor-month carry an item. Some but not all do. No scans, so search is measured."""
    out = []
    keys = sorted(groups)
    rng.shuffle(keys)
    made = Counter()
    for vendor, month in keys:
        group = groups[vendor, month]
        split = split_of(group)
        if split is None or made[split] == 10 or any(d.get("scanned") for d in group):
            continue
        has = defaultdict(list)  # item name -> [(document, page)]
        for d in group:
            for item, page in zip(d["items"], d["item_pages"]):
                has[item["item"].split(" #")[0]].append((d, page))
        total = len({d["number"] for d in group})
        usable = sorted(i for i, hits in has.items() if len({d["number"] for d, _ in hits}) < total)
        if not usable:
            continue
        item = rng.choice(usable)
        wording = "printed" if made[split] < 5 else "paraphrase"
        made[split] += 1
        phrase = item if wording == "printed" else PARAPHRASES[item]
        sources = [{"file": f, "page": p} for f, p in sorted({(d["file"], p) for d, p in has[item]})]
        question = _question(f"Which {vendor} invoices from {month} 2026 include {phrase}?", "line_item",
                             sorted({d["number"] for d, _ in has[item]}), sources, split)
        out.append(question | {"wording": wording})
    return out
