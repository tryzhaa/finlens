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


def test_model_never_sees_personal_details_and_gets_real_values_back(tmp_path):
    """Both the first call and the retry are masked."""
    seen = []
    answer = GOOD | {"bank_account": "<BANK_ACCOUNT_1>"}

    class Fake:
        model = "fake"

        def complete(self, system, user, schema):
            seen.append(user)
            return Reply("not json" if len(seen) == 1 else json.dumps(answer), 1, 1, 0.0)

    result = extract("Phone: +91 90000 00001\nBank A/c: 000111701232", Fake())
    assert len(seen) == 2
    assert all("000111701232" not in s and "90000 00001" not in s for s in seen)
    assert result.data.bank_account == "000111701232"
    assert result.vault["<BANK_ACCOUNT_1>"] == ("BANK_ACCOUNT", "000111701232")


def test_invented_placeholder_is_not_kept_as_a_value():
    answer = GOOD | {"bank_account": "<BANK_ACCOUNT_7>"}

    class Fake:
        model = "fake"

        def complete(self, system, user, schema):
            return Reply(json.dumps(answer), 1, 1, 0.0)

    assert extract("no account here", Fake()).data.bank_account is None


def fixed_reply(**changes):
    class Fake:
        model = "fake"

        def complete(self, system, user, schema):
            return Reply(json.dumps(GOOD | changes), 1, 1, 0.0)

    return Fake()


def test_the_only_hidden_account_wins_over_what_the_model_wrote():
    text = "Bank A/c: 000111701232 IFSC: ZZZZ0000009"
    assert extract(text, fixed_reply(bank_account="0000009")).data.bank_account == "000111701232"


def test_with_two_accounts_only_an_issued_placeholder_is_accepted():
    text = "Account No 000111701232\nAccount No 000111999999"
    picked = extract(text, fixed_reply(bank_account="<BANK_ACCOUNT_2>"))
    assert picked.data.bank_account == "000111999999"
    assert extract(text, fixed_reply(bank_account="0000009")).data.bank_account is None


def test_a_po_number_that_is_not_on_the_page_is_dropped():
    assert extract("PO Ref: PO-A-1", fixed_reply(po_number="PO-A-1")).data.po_number == "PO-A-1"
    assert extract("no order here", fixed_reply(po_number="0.00")).data.po_number is None


def test_a_po_number_found_only_inside_an_amount_is_dropped():
    assert extract("Total INR 48,000.00", fixed_reply(po_number="0.00")).data.po_number is None
