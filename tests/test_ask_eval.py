import pytest
from evals.ask import answer_correct, check_regression, citations_correct, mrr_at_10, recall_at_5

from finlens.ask.answer import Answer, Source


def q(kind, answer, sources=()):
    return {"type": kind, "answer": answer, "sources": [{"file": f, "page": p} for f, p in sources]}


def a(value, *sources):
    return Answer(value, [Source(f, p) for f, p in sources], "sql")


def test_amounts_and_counts_compare_as_numbers():
    assert answer_correct(q("sum", "1500.00"), a("1500"))
    assert not answer_correct(q("sum", "1500.00"), a("1500.01"))
    assert answer_correct(q("count", 5), a("5"))
    assert answer_correct(q("max", "PBS-2026-023"), a("pbs-2026-023"))
    assert not answer_correct(q("max", "PBS-2026-023"), a(["PBS-2026-023", "PBS-2026-024"]))
    assert not answer_correct(q("lookup", "1.00"), a(None))


def test_a_list_is_compared_as_a_set():
    wanted = q("line_item", ["A-1", "A-2"])
    assert answer_correct(wanted, a(["A-2", "A-1"]))
    assert not answer_correct(wanted, a(["A-1"]))
    assert not answer_correct(wanted, a(["A-1", "A-2", "A-3"]))


def test_not_found_needs_no_value_and_no_source():
    assert answer_correct(q("not_found", "not found"), a(None))
    assert not answer_correct(q("not_found", "not found"), a(None, ("x.pdf", 1)))
    assert not answer_correct(q("not_found", "not found"), a("10%"))


def test_citations_must_match_exactly_but_either_duplicate_copy_counts():
    keys = {"a.pdf": "one", "a-copy.pdf": "one", "b.pdf": "two"}
    wanted = q("sum", "1", [("a.pdf", 1), ("a-copy.pdf", 1), ("b.pdf", 2)])
    assert citations_correct(wanted, a("1", ("a-copy.pdf", 1), ("b.pdf", 2)), keys)
    assert not citations_correct(wanted, a("1", ("a.pdf", 1)), keys)
    assert not citations_correct(wanted, a("1", ("a.pdf", 1), ("b.pdf", 1)), keys)
    assert not citations_correct(wanted, a("1", ("a.pdf", 1), ("b.pdf", 2), ("c.pdf", 1)), keys)


def test_search_scores():
    ranked = [(str(n), 1) for n in range(12)]
    assert recall_at_5(ranked, {("0", 1), ("4", 1), ("5", 1), ("11", 1)}) == 0.5
    assert mrr_at_10(ranked, {("2", 1)}) == pytest.approx(1 / 3)
    assert mrr_at_10(ranked, {("10", 1)}) == 0.0


def test_any_score_falling_fails_the_check():
    base = {"types": {"sum": {"answer": 0.8, "citations": 0.6}}, "search": {"hybrid": {"recall": 0.9}}}
    check_regression(base, base)
    for worse in ({"types": {"sum": {"answer": 0.8, "citations": 0.4}}, "search": base["search"]},
                  {"types": base["types"], "search": {"hybrid": {"recall": 0.8}}},
                  {"types": {}, "search": base["search"]}):
        with pytest.raises(SystemExit, match="Regression"):
            check_regression(worse, base)
