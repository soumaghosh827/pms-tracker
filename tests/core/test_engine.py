from pmsgains.core.engine import run_quarters
from pmsgains.core.models import OTHER, Txn
from pmsgains.core.quarters import fy_quarters

from .helpers import D, buy, lot, sell

Q = fy_quarters(2025)[:1]


def test_duplicates_are_excluded_but_flagged():
    t = buy("A", D(2025, 5, 1), 10, 1000.0)
    res = run_quarters([t, t, sell("A", D(2025, 6, 1), 10, 1500.0, row=3)], [], Q, {})
    assert res.quarters[0].stcg == 500.0
    assert [f.kind for f in res.flags] == ["exact duplicate row excluded"]


def test_corporate_action_holds_only_that_security():
    ca = Txn("A", D(2025, 5, 1), OTHER, 5, 0.0, 0.0, 0.0, None, "Merger", 9)
    txns = [ca, buy("B", D(2025, 5, 2), 1, 10.0), sell("B", D(2025, 5, 3), 1, 12.0, row=3)]
    res = run_quarters(txns, [lot("A", D(2025, 1, 1), 5, 10.0)], Q, {})
    assert set(res.held) == {"A"} and [q.security for q in res.quarters] == ["B"]
    assert [(l.security, l.quantity) for l in res.closing] == [("A", 5)]


def test_trades_outside_the_quarters_are_ignored():
    res = run_quarters([buy("A", D(2025, 3, 30), 1, 10.0)], [], Q, {})
    assert res.quarters == [] and res.closing == []
    assert set(res.held) == {"A"}


def test_long_term_months_is_passed_through():
    res = run_quarters([sell("A", D(2025, 6, 1), 1, 150.0)], [lot("A", D(2024, 5, 1), 1, 100.0)], Q, {},
                       long_months=24)
    assert res.realised[0].term == "STCG"
