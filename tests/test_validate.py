from decimal import Decimal

import pytest

from finlens.validate.gstin import is_valid_gstin, make_gstin
from finlens.validate.money import money


def test_make_gstin():
    assert make_gstin("32", "ZZZPK0001A") == "32ZZZPK0001A1ZC"
    assert make_gstin("29", "ZZZPM0003C") == "29ZZZPM0003C1ZR"


def test_accepts_good_gstin():
    assert is_valid_gstin("32ZZZPK0001A1ZC")


@pytest.mark.parametrize("bad", ["32ZZZPK0001A1Z1", "32ZZZPK0001A1Z", "", "32zzzpk0001a1zc"])
def test_rejects_bad_gstin(bad):
    assert not is_valid_gstin(bad)


def test_money_rounds_half_up():
    assert money("2.005") == Decimal("2.01")


def test_money_rejects_float():
    with pytest.raises(TypeError):
        money(2.5)
