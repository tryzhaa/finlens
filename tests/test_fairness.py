"""The data must not give away which invoices are bad, or let a model score by memorising."""
import re
from collections import defaultdict
from decimal import Decimal

import pytest

from finlens.validate.gstin import is_valid_gstin
from gen.documents import build_clean
from gen.errors import plant
from gen.render import LAYOUTS
from gen.world import VENDORS


@pytest.fixture(scope="module")
def invoices():
    return [d for d in plant(build_clean(7), 7) if d["doc_type"] == "invoice"]


def planted(invoices, error):
    return [d for d in invoices if error in d["planted_errors"]]


def test_bad_invoices_are_mixed_through_the_ids(invoices):
    bad = [n for n, d in enumerate(invoices) if d["planted_errors"]]
    assert bad[0] < 100 and bad[-1] > 350
    assert [d["id"] for d in invoices] == [f"INV{n:04d}" for n in range(1, len(invoices) + 1)]
    received = [d["received_at"] for d in invoices]
    assert received == sorted(received)


def test_sequence_numbers_do_not_give_errors_away(invoices):
    highest = defaultdict(int)
    for d in invoices:
        if not d["planted_errors"]:
            highest[d["vendor"]] = max(highest[d["vendor"]], int(d["number"].split("-")[2]))
    fresh = [d for d in invoices if d["planted_errors"] and d["planted_errors"][0] != "near_duplicate"]
    above = [d for d in fresh if int(d["number"].split("-")[2]) > highest[d["vendor"]]]
    assert len(above) < 12


def test_no_telltale_values(invoices):
    assert not any(d["bank_account"].startswith("000999") for d in invoices)
    suffixes = {re.sub(r"^\w+-2026-\d{3}", "", d["number"]) for d in planted(invoices, "near_duplicate")}
    assert len(suffixes) >= 3
    deltas = {Decimal(d["total"]) - sum(Decimal(d[k]) for k in ("subtotal", "cgst", "sgst", "igst"))
              for d in planted(invoices, "tampered_total")}
    assert len(deltas) > 10 and min(deltas) < 0 < max(deltas)
    assert any(d["po_number"] for d in invoices if d["planted_errors"])


def test_each_vendor_has_every_template_and_both_splits(invoices):
    for v in VENDORS:
        mine = [d for d in invoices if d["vendor"] == v.name]
        assert {d["template"] for d in mine if d["split"] == "train"} == {"T1", "T2", "T3", "T4"}
        assert {d["split"] for d in mine} == {"train", "dev", "test"}


def test_held_out_personal_values_are_new(invoices):
    """Bank accounts are exempt: the vendor master ties them to the vendor."""
    def values(splits):
        return {p["value"] for d in invoices if d["split"] in splits for p in d["pii"]
                if p["type"] != "BANK_ACCOUNT"}
    assert not values({"train"}) & values({"dev", "test"})


def test_a_vendor_month_is_in_only_one_held_out_split(invoices):
    splits = defaultdict(set)
    for d in invoices:
        if d["split"] != "train":
            splits[d["vendor"], d["issue_date"][:7]].add(d["split"])
    assert all(len(s) == 1 for s in splits.values())


def test_no_template_claims_to_be_a_bill_of_supply():
    assert not any("BILL OF SUPPLY" in layout.title.upper() for layout in LAYOUTS.values())


@pytest.mark.parametrize("bad", [None, "\u0663\u0662ZZZPK0001A1ZC"])
def test_gstin_validator_never_raises(bad):
    assert not is_valid_gstin(bad)
