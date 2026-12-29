import pytest

from evals.risk import check_regression, summarise_risk


def record(errors, decision, reasons=()):
    return {"errors": list(errors), "decision": decision, "reasons": list(reasons)}


def test_rates():
    summary = summarise_risk([
        record(["duplicate"], "queued", ["duplicate"]),
        record(["duplicate"], "queued", ["unreadable"]),
        record(["wrong_currency"], "approved"),
        record([], "approved"),
        record([], "queued", ["low_confidence_number"]),
    ])
    assert summary["per_error"]["duplicate"] == {"invoices": 2, "named": 0.5, "held": 1.0}
    assert summary["catch_rate"] == pytest.approx(2 / 3)
    assert summary["false_flag_rate"] == 0.5
    assert summary["straight_through_rate"] == 0.4
    assert summary["error_rate_approved"] == 0.5


@pytest.mark.parametrize("name, value", [
    ("catch_rate", 0.8), ("false_flag_rate", 0.2), ("error_rate_approved", 0.1),
    ("straight_through_rate", 0.4)])
def test_a_worse_rate_fails(name, value):
    base = {"catch_rate": 0.9, "false_flag_rate": 0.1, "straight_through_rate": 0.5,
            "error_rate_approved": 0.0}
    check_regression(base, base)
    with pytest.raises(SystemExit):
        check_regression(base | {name: value}, base)
