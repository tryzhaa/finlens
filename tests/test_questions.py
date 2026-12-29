import json
import re
from collections import Counter
from datetime import date
from decimal import Decimal

import pymupdf
import pytest

from gen.documents import build_clean
from gen.errors import plant
from gen.questions import PARAPHRASES, build_questions, check_mix
from gen.render import LAYOUTS
from make_data import main


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("a")
    main(7, out)
    load = lambda name: json.loads((out / name).read_text())
    return out, load("ground_truth.json"), load("questions.json")


def test_question_mix(built):
    _, _, questions = built
    assert Counter(q["type"] for q in questions) == {
        "lookup": 20, "sum": 10, "count": 8, "max": 6, "risk": 8, "not_found": 8, "line_item": 20}
    assert Counter(q["split"] for q in questions) == {"dev": 40, "test": 40}
    assert len({q["question"] for q in questions}) == 80


def test_at_least_30_source_documents(built):
    assert len({s["file"] for q in built[2] for s in q["sources"]}) >= 30


def records_for(question, docs):
    """Find the invoices a sum, count or max question is about, from its words alone."""
    vendor, month = re.search(r"(?:by|did|from) (.+?) (?:issue )?in (\w+) 2026", question).groups()
    found = [d for d in docs if d["doc_type"] == "invoice" and d["vendor"] == vendor
             and date.fromisoformat(d["issue_date"]).strftime("%B") == month]
    if "INR" in question:
        found = [d for d in found if d["currency"] == "INR"]
    return found


def test_sum_count_max_recompute_from_all_records(built):
    _, docs, questions = built
    for q in (q for q in questions if q["type"] in ("sum", "count", "max")):
        records = records_for(q["question"], docs)
        assert {s["file"] for s in q["sources"]} == {d["file"] for d in records}, q["id"]
        unique = list({d["number"]: d for d in records}.values())
        if q["type"] == "sum":
            assert Decimal(q["answer"]) == sum(Decimal(d["total"]) for d in unique), q["id"]
        elif q["type"] == "count":
            assert q["answer"] == len(unique), q["id"]
        else:
            ranked = sorted(unique, key=lambda d: Decimal(d["total"]), reverse=True)
            assert Decimal(ranked[0]["total"]) > Decimal(ranked[1]["total"]), q["id"]
            assert q["answer"] == ranked[0]["number"], q["id"]
        assert {d["split"] for d in records} <= {"train", q["split"]}, q["id"]


def test_lookup_answers_match_the_named_invoice(built):
    _, docs, questions = built
    fields = {"GSTIN": "vendor_gstin", "total": "total", "Which vendor": "vendor", "due": "due_date"}
    for q in (q for q in questions if q["type"] == "lookup"):
        number = re.search(r"invoice (\S+?)(?: due|\?)", q["question"]).group(1)
        [doc] = [d for d in docs if d["doc_type"] == "invoice" and d["number"] == number]
        field = next(f for word, f in fields.items() if word in q["question"])
        assert q["answer"] == doc[field], q["id"]
        assert q["sources"] == [{"file": doc["file"], "page": doc["field_pages"][field]}], q["id"]


def test_risk_answers_match_the_planted_error(built):
    _, docs, questions = built
    errors = {"received more than once": "duplicate", "no vendor GSTIN": "missing_tax_id",
              "due before": "due_before_issue", "does not add up": "tampered_total"}
    for q in (q for q in questions if q["type"] == "risk"):
        error = next(e for words, e in errors.items() if words in q["question"])
        hits = {d["number"] for d in records_for(q["question"], docs) if error in d["planted_errors"]}
        assert hits == {q["answer"]}, q["id"]


def test_pdfs_say_what_the_records_say(built):
    out, docs, _ = built
    patterns = [r"ZZZPA\d{4}[A-Z]", r"\+91 \d{5} \d{5}", r"[\w.]+@[\w.]+", r"0\d{3} \d{4} \d{4}",
                r"\b000\d{9}\b"]
    for d in (d for d in docs if not d["scanned"]):
        with pymupdf.open(out / "out" / "docs" / d["file"]) as pdf:
            text = "\n".join(page.get_text() for page in pdf)
        lines = text.splitlines()
        layout = LAYOUTS[d["template"]]
        for label, key in ((layout.issued, "issue_date"), (layout.due, "due_date")):
            printed = date.fromisoformat(d[key]).strftime(layout.date_format)
            assert f"{label}: {printed}" in lines, d["id"]
        for item in d["items"]:
            assert f"{Decimal(item['amount']):,.2f}" in lines, d["id"]
        found = {m for p in patterns for m in re.findall(p, text)}
        assert found == {p["value"] for p in d["pii"] if p["type"] != "PERSON"}, d["id"]
        for p in d["pii"]:
            assert p["value"] in text, d["id"]
        if not d["vendor_gstin"]:
            assert d["field_pages"]["vendor_gstin"] is None and "GSTIN" not in text, d["id"]


def test_wrong_question_mix_is_refused():
    with pytest.raises(ValueError, match="question mix"):
        check_mix([])


def test_any_seed_gives_the_full_mix():
    for seed in range(40):
        docs = plant(build_clean(seed), seed)
        for d in docs:
            d["pages"] = 2 if len(d["items"]) == 40 else 1
            d["field_pages"] = dict.fromkeys(("number", "vendor", "vendor_gstin", "issue_date",
                                              "due_date"), 1) | {"total": d["pages"]}
            d["item_pages"] = [1] * len(d["items"])
        build_questions(docs, seed)


def test_vendor_master_is_written(built):
    master = json.loads((built[0] / "vendors.json").read_text())
    assert len(master) == 12 and all(v["bank_account"] and v["gstin"] for v in master)


def test_sources_are_held_out_documents(built):
    _, docs, questions = built
    by_file = {d["file"]: d for d in docs}
    for q in questions:
        if q["type"] in ("lookup", "risk"):
            assert {by_file[s["file"]]["split"] for s in q["sources"]} == {q["split"]}, q["id"]


def test_some_answers_are_on_page_two(built):
    assert any(s["page"] == 2 for q in built[2] if q["type"] == "lookup" for s in q["sources"])


def test_documents_written_and_some_scanned(built):
    out, docs, _ = built
    assert all((out / "out" / "docs" / d["file"]).exists() for d in docs)
    scanned = [d for d in docs if d["scanned"]]
    assert len(scanned) == 40 and all(d["split"] != "train" for d in scanned)


def test_same_seed_same_files(built, tmp_path):
    main(7, tmp_path)
    for name in ("ground_truth.json", "questions.json"):
        assert (tmp_path / name).read_bytes() == (built[0] / name).read_bytes()


def test_line_item_answers_match_the_items(built):
    _, docs, questions = built
    asked = [q for q in questions if q["type"] == "line_item"]
    assert Counter((q["split"], q["wording"]) for q in asked) == {
        (s, w): 5 for s in ("dev", "test") for w in ("printed", "paraphrase")}
    for q in asked:
        vendor, month, phrase = re.fullmatch(
            r"Which (.+) invoices from (\w+) 2026 include (.+)\?", q["question"]).groups()
        item = next(i for i, p in PARAPHRASES.items() if phrase.casefold() in (i.casefold(), p.casefold()))
        group = [d for d in docs if d["doc_type"] == "invoice" and d["vendor"] == vendor
                 and date.fromisoformat(d["issue_date"]).strftime("%B") == month]
        hits = [d for d in group if any(i["item"].split(" #")[0] == item for i in d["items"])]
        assert q["answer"] == sorted({d["number"] for d in hits}), q["id"]
        assert 0 < len(q["answer"]) < len({d["number"] for d in group}), q["id"]
        assert not any(d["scanned"] for d in group), q["id"]
        assert {(s["file"], s["page"]) for s in q["sources"]} == {
            (d["file"], p) for d in hits for i, p in zip(d["items"], d["item_pages"])
            if i["item"].split(" #")[0] == item}, q["id"]
