from pmsgains.core.fifo import run_fifo
from pmsgains.core.quarters import fy_quarters

from .helpers import D, buy, lot, sell

OPEN = [lot("A", D(2025, 1, 10), 10, 100.0)]
TX = [buy("A", D(2025, 5, 1), 10, 1200.0, row=1), sell("A", D(2025, 6, 10), 15, 2250.0, row=2)]


def test_notional_reversal_and_movement_with_rates():
    q = fy_quarters(2025)[:1]
    rates = {("A", D(2025, 3, 31)): 110.0, ("A", D(2025, 6, 30)): 130.0}
    res = run_fifo(TX, OPEN, q, rates)
    row = res.quarters[0]
    assert row.reversal == 100.0            # 10 old units x (110 - 100); same-quarter buy gets none
    assert row.notional_closing == 50.0     # 5 units x (130 - 120)
    assert row.notional_movement == -50.0   # 50 - 100 (notional at previous quarter-end)
    assert res.realised[0].reversal == 100.0 and res.realised[1].reversal is None


def test_missing_rates_give_none_not_zero_and_are_listed():
    res = run_fifo(TX, OPEN, fy_quarters(2025)[:1], {})
    row = res.quarters[0]
    assert (row.notional_closing, row.notional_movement, row.reversal) == (None, None, None)
    assert res.rates_needed == {("A", D(2025, 3, 31)), ("A", D(2025, 6, 30))}
    assert row.ltcg == 0 and row.stcg == 650.0  # realised gain does not need rates


def test_rate_date_can_differ_from_quarter_end():
    q = fy_quarters(2025, {D(2025, 3, 31): D(2025, 3, 28)})[:1]
    rates = {("A", D(2025, 3, 28)): 110.0, ("A", D(2025, 6, 30)): 130.0}
    assert run_fifo(TX, OPEN, q, rates).quarters[0].reversal == 100.0


def test_quarter_with_no_trades_still_gets_notional_gain():
    q = fy_quarters(2025)[:2]
    rates = {("A", D(2025, 3, 31)): 110.0, ("A", D(2025, 6, 30)): 120.0, ("A", D(2025, 9, 30)): 125.0}
    res = run_fifo([], OPEN, q, rates)
    q2 = res.quarters[1]
    assert (q2.quarter, q2.closing_quantity) == ("Q2", 10)
    assert (q2.notional_closing, q2.notional_movement) == (250.0, 50.0)  # 10*(125-100); 250 - 200
