from collections import Counter

import pytest

from gen.documents import build_clean
from gen.errors import ERROR_TYPES, plant, violations


@pytest.fixture(scope="module")
def invoices():
    return [d for d in plant(build_clean(7), 7) if d["doc_type"] == "invoice"]


def test_fifteen_per_type(invoices):
    assert Counter(e for d in invoices for e in d["planted_errors"]) == {t: 15 for t in ERROR_TYPES}
    assert len(invoices) == 435
    assert len({d["id"] for d in invoices}) == 435


def test_violations_match_planted(invoices):
    """Covers clean documents too: they must have no violations at all."""
    for n, d in enumerate(invoices):
        assert violations(d, invoices[:n]) == set(d["planted_errors"]), d["id"]


def test_errors_only_on_held_out_templates(invoices):
    assert all(d["template"] in ("T5", "T6") for d in invoices if d["planted_errors"])


def test_duplicate_shares_split_with_original(invoices):
    for n, d in enumerate(invoices):
        if d["planted_errors"] in (["duplicate"], ["near_duplicate"]):
            originals = [o for o in invoices[:n] if (o["vendor"], o["total"], o["issue_date"])
                         == (d["vendor"], d["total"], d["issue_date"])]
            assert [o["split"] for o in originals] == [d["split"]]


def test_both_splits_get_each_type(invoices):
    for error in ERROR_TYPES:
        assert {d["split"] for d in invoices if error in d["planted_errors"]} == {"dev", "test"}


def test_plant_does_not_change_its_input():
    clean = build_clean(7)
    plant(clean, 7)
    assert clean == build_clean(7)
