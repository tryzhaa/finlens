import json
import re
from datetime import date
from decimal import Decimal

import pytest

from finlens.extract.extractor import extract
from finlens.extract.llm import CachedLLM, CacheMiss, Reply
from finlens.extract.schema import InvoiceFields, json_schema

GOOD = {"number": "BKS-2026-001", "vendor": "Blue Kite Stationery", "vendor_gstin": None,
        "issue_date": "2026-01-23", "due_date": "2026-02-07", "currency": "INR", "subtotal": "4,800.00",
        "cgst": "INR 432.00", "sgst": "432.00", "igst": "0", "total": "5664.00",
        "bank_account": "000111088888", "po_number": None}


class FakeLLM:
    model = "fake"

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def complete(self, system, user, schema):
        self.prompts.append(user)
        return Reply(self.replies.pop(0), 10, 5, 0.1)


def test_parses_amounts_and_dates():
    result = extract("text", FakeLLM(json.dumps(GOOD)))
    assert result.data.subtotal == Decimal("4800.00")
    assert result.data.cgst == Decimal("432.00")
    assert result.data.issue_date == date(2026, 1, 23)
    assert result.attempts == 1 and result.input_tokens == 10


def test_retries_once_with_the_error():
    llm = FakeLLM("not json", json.dumps(GOOD))
    result = extract("text", llm)
    assert result.data and result.attempts == 2 and result.input_tokens == 20
    assert "rejected" in llm.prompts[1]


def test_gives_up_after_one_retry():
    result = extract("text", FakeLLM("{}", json.dumps(GOOD | {"total": "lots"})))
    assert result.data is None and result.attempts == 2 and "total" in result.error


def test_cache_replays_without_calling_the_model(tmp_path):
    first = CachedLLM(FakeLLM("a"), tmp_path)
    assert first.complete("s", "u", {}).text == "a"
    again = CachedLLM(FakeLLM(), tmp_path)
    assert again.complete("s", "u", {}).text == "a"


def test_replay_only_refuses_a_new_prompt(tmp_path):
    with pytest.raises(CacheMiss):
        CachedLLM(FakeLLM("a"), tmp_path, replay_only=True).complete("s", "new", {})


def test_schema_restricts_amounts_and_dates():
    properties = json_schema()["properties"]
    for name in ("subtotal", "cgst", "sgst", "igst", "total"):
        assert re.fullmatch(properties[name]["pattern"], "4800.00")
        for bad in ("$4,800.00", "9%", ""):
            assert not re.fullmatch(properties[name]["pattern"], bad)
    assert re.fullmatch(properties["due_date"]["pattern"], "2026-02-07")
    assert not re.fullmatch(properties["due_date"]["pattern"], "07-02-2026")


@pytest.mark.parametrize("printed, value", [
    ("1,234.50", "1234.50"), ("12,34,567.00", "1234567.00"), ("INR 4,800", "4800.00"), ("0", "0.00")])
def test_reads_western_and_indian_grouping(printed, value):
    assert InvoiceFields.model_validate(GOOD | {"total": printed}).total == Decimal(value)


@pytest.mark.parametrize("bad", ["1.234,50", "4.800,00", "12,34", "100.999", "9999999999999.00"])
def test_refuses_amounts_it_could_misread(bad):
    with pytest.raises(ValueError):
        InvoiceFields.model_validate(GOOD | {"total": bad})


def test_changed_model_options_are_not_served_from_cache(tmp_path):
    first, second = FakeLLM("a"), FakeLLM("b")
    first.options, second.options = {"num_ctx": 8192}, {"num_ctx": 512}
    assert CachedLLM(first, tmp_path).complete("s", "u", {}).text == "a"
    assert CachedLLM(second, tmp_path).complete("s", "u", {}).text == "b"
