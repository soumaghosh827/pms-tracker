from pmsgains.core.engine import run_quarters
from pmsgains.core.quarters import fy_quarters
from pmsgains.core.rollup import rollup

from .helpers import D, buy, lot, sell

Q = fy_quarters(2025)[:1]
RATES = {("A", D(2025, 3, 31)): 110.0, ("A", D(2025, 6, 30)): 130.0}
TX = [buy("A", D(2025, 5, 1), 10, 1200.0), sell("A", D(2025, 6, 10), 15, 2250.0, row=2)]
OPEN = [lot("A", D(2025, 1, 10), 10, 100.0)]


def test_company_total_is_sum_of_pms_and_final_when_nothing_excluded():
    one = run_quarters(TX, OPEN, Q, RATES)
    rep = rollup({"P1": one, "P2": one}, "Q1")
    assert rep.status == "FINAL" and rep.exclusions == []
    assert rep.by_pms["P1"].realised_stcg == 650.0
    assert rep.company.realised_stcg == 1300.0 and rep.company.notional_closing == 100.0


def test_missing_rate_makes_report_provisional_with_reason():
    rep = rollup({"P1": run_quarters(TX, OPEN, Q, {})}, "Q1")
    assert rep.status == "PROVISIONAL"
    assert [(e.pms, e.security) for e in rep.exclusions] == [("P1", "A")]
    assert rep.company.realised_stcg == 650.0 and rep.company.notional_closing == 0.0


def test_held_security_is_listed_as_exclusion():
    rep = rollup({"P1": run_quarters([sell("A", D(2025, 5, 1), 11, 1100.0)], OPEN, Q, {})}, "Q1")
    assert rep.status == "PROVISIONAL" and "oversell" in rep.exclusions[0].reason
