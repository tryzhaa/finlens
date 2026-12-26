import json
from pathlib import Path

import pytest
from training.fields import fields_from_spans
from training.labels import spans

from finlens.ingest.pdf import NoTextError, read_pages

ROOT = Path(__file__).parent.parent
DOCS = [d for d in json.loads((ROOT / "data" / "ground_truth.json").read_text()) if d["split"] != "test"]


def text_of(doc):
    return "\n".join(p.text for p in read_pages(ROOT / "data" / "out" / "docs" / doc["file"]))


@pytest.fixture(scope="module")
def readable():
    if not (ROOT / "data" / "out" / "docs").exists():
        pytest.skip("run data/make_data.py first")
    out = []
    for doc in DOCS:
        try:
            out.append((doc, text_of(doc)))
        except NoTextError:
            pass
    return out


def test_labels_cover_every_document_and_decode_to_the_answer_key(readable):
    """Round trip: perfect spans must give perfect fields, or the scores are meaningless."""
    for doc, text in readable:
        got = fields_from_spans(text, spans(text, doc))
        for name, value in got.items():
            want = doc.get(name)
            if name == "po_number" and doc["doc_type"] != "invoice":
                want = None
            assert value == want, (doc["id"], name, value, want)


def test_subtotal_is_labelled_on_its_own_line_not_on_an_equal_item_line(readable):
    doc, text = next((d, t) for d, t in readable if d["doc_type"] == "invoice" and len(d["items"]) == 1)
    start = next(s for s, _, label in spans(text, doc) if label == "SUBTOTAL")
    assert text[:start].rsplit("\n", 1)[1].startswith("Subtotal ")


def test_missing_value_fails_loudly(readable):
    doc, text = readable[0]
    with pytest.raises(ValueError, match="NUMBER"):
        spans(text, doc | {"number": "NOPE-1"})


def test_bad_predicted_spans_become_empty_values_not_errors():
    text = "soon lots"
    got = fields_from_spans(text, [(0, 4, "ISSUE_DATE"), (5, 9, "TOTAL")])
    assert got["issue_date"] is None and got["total"] is None
    assert got["cgst"] == "0.00"  # no tax line means no tax


def test_free_text_name_is_labelled_where_it_was_added():
    from training.names import add_name

    text, found = add_name("abc", [(0, 1, "X")], "Please ask {} about this.", "Ira Sen")
    start, end, label = found[-1]
    assert (text[start:end], label) == ("Ira Sen", "PERSON")
    assert text.startswith("abc\n") and found[0] == (0, 1, "X")


def test_train_and_dev_names_and_sentences_do_not_overlap():
    from training.names import DEV, TRAIN

    assert not set(TRAIN[0]) & set(DEV[0])
    assert not set(TRAIN[1]) & set(DEV[1])


def test_wilson_interval_is_not_certain_after_a_perfect_score():
    from training.report import wilson

    low, high = wilson(139, 139)
    assert 0.97 < low < 0.98 and high == 1.0
