from decimal import Decimal

import pytest
from evals import run as runner
from evals.metrics import check_regression, field_correct, summarise
from evals.run import main, pick_documents

from finlens.extract.schema import AMOUNTS


def test_compares_amounts_by_value_and_text_loosely():
    assert field_correct("total", Decimal("5664.00"), "5664")
    assert field_correct("vendor", " blue kite  stationery", "Blue Kite Stationery")
    assert not field_correct("total", Decimal("5664.01"), "5664.00")
    assert not field_correct("number", "BKS-2026-001A", "BKS-2026-001")


def test_missing_and_invented_values_are_wrong():
    assert field_correct("po_number", None, None)
    assert not field_correct("po_number", "PO-1", None)
    assert not field_correct("vendor_gstin", None, "32ZZZ")


def test_failed_documents_count_against_the_score():
    ok = {name: True for name in ("number", *AMOUNTS)}
    result = summarise([ok, {name: False for name in ok}])
    assert result["field_accuracy"] == 0.5 and result["documents_all_correct"] == 0.5
    low, high = result["ci"]
    assert low <= 0.5 <= high


BASE = {"documents": 100, "field_accuracy": 0.9, "documents_all_correct": 0.8,
        "per_field": {"total": 0.9, "vendor": 0.9}}


def test_regression_gate_passes_an_equal_run():
    check_regression(BASE, BASE)


@pytest.mark.parametrize("change", [
    {"per_field": {"total": 0.89, "vendor": 1.0}},  # one field drops while the average rises
    {"documents_all_correct": 0.79},
    {"documents": 5},
])
def test_regression_gate_fails(change):
    with pytest.raises(SystemExit):
        check_regression(BASE | change, BASE)


@pytest.mark.parametrize("argv", [
    ["--check", "--limit", "5"], ["--check", "--split", "train"], ["--check", "--model", "other"],
    ["--update-baseline", "--limit", "5"], ["--limit", "0"],
])
def test_runs_that_cannot_be_compared_are_refused(argv):
    with pytest.raises(SystemExit) as refusal:
        main(["--replay", *argv])
    assert refusal.value.code == 2


@pytest.fixture
def fake_run(tmp_path, monkeypatch):
    """main() against a temporary evals folder, with a chosen score instead of a model."""
    def go(correct: bool, *argv):
        record = {"id": "a", "failure": None, "seconds": 1.0, "tokens": 1,
                  "correct": {"total": correct, "vendor": True}}
        monkeypatch.setattr(runner, "run", lambda docs, llm, conn=None: [record])
        monkeypatch.setattr(runner, "EVALS", tmp_path)
        monkeypatch.delenv("DATABASE_URL", raising=False)
        main(list(argv))
    go.baseline = tmp_path / "baseline.json"
    return go


def test_a_live_run_never_moves_the_baseline_by_itself(fake_run):
    fake_run(True, "--update-baseline")
    saved = fake_run.baseline.read_text()
    with pytest.raises(SystemExit, match="Regression"):
        fake_run(False)
    assert fake_run.baseline.read_text() == saved
    fake_run(False, "--update-baseline")
    assert fake_run.baseline.read_text() != saved


def test_test_split_needs_final_flag():
    docs = [{"doc_type": "invoice", "split": "test", "id": "a"}]
    with pytest.raises(SystemExit):
        pick_documents(docs, "test", None, final=False)
    assert pick_documents(docs, "test", None, final=True) == docs
