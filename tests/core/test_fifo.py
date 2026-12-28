import datetime as dt

from pmsgains.core.fifo import run_fifo
from pmsgains.core.quarters import fy_quarters

from .helpers import D, buy, lot, sell

Q = fy_quarters(2025)


def test_sale_consumes_oldest_lot_first_and_splits_term():
    opening = [lot("A", D(2024, 5, 10), 10, 100.0), lot("A", D(2025, 2, 1), 10, 120.0)]
    res = run_fifo([sell("A", D(2025, 6, 11), 15, 2250.0)], opening, Q[:1], {})
    a, b = res.realised
    assert (a.purchase_date, a.quantity, a.gain, a.term) == (D(2024, 5, 10), 10, 500.0, "LTCG")
    assert (b.purchase_date, b.quantity, b.gain, b.term) == (D(2025, 2, 1), 5, 150.0, "STCG")
    (row,) = res.quarters
    assert (row.ltcg, row.stcg, row.closing_quantity) == (500.0, 150.0, 5)


def test_each_line_records_what_the_lot_held_before_the_sale():
    opening = [lot("A", D(2024, 5, 10), 10, 100.0), lot("A", D(2025, 2, 1), 10, 120.0)]
    sales = [sell("A", D(2025, 6, 11), 4, 600.0), sell("A", D(2025, 6, 12), 9, 1350.0, row=3)]
    res = run_fifo(sales, opening, Q[:1], {})
    assert [(x.quantity, x.held) for x in res.realised] == [(4, 10), (6, 6), (3, 10)]
    assert [x.total_held for x in res.realised] == [20, 16, 16]


def test_sale_dated_exactly_12_months_after_purchase_is_short_term():
    res = run_fifo([sell("A", D(2025, 5, 10), 1, 150.0)], [lot("A", D(2024, 5, 10), 1, 100.0)], Q[:1], {})
    assert res.realised[0].term == "STCG"


def test_buy_is_processed_before_sale_on_the_same_day():
    txns = [sell("A", D(2025, 5, 1), 5, 600.0, row=1), buy("A", D(2025, 5, 1), 5, 500.0, row=2)]
    res = run_fifo(txns, [], Q[:1], {})
    assert res.realised[0].gain == 100.0 and not res.held


def test_oversell_holds_security_and_excludes_it_from_results():
    res = run_fifo([sell("A", D(2025, 5, 1), 8, 800.0)], [lot("A", D(2025, 1, 1), 5, 100.0)], Q[:1], {})
    assert "A" in res.held and res.realised == [] and res.quarters == []
    assert [(l.quantity, l.unit_cost) for l in res.closing] == [(5, 100.0)]  # opening carried unchanged
    assert res.flags[0].kind == "oversell: sale larger than quantity held"


def test_fractional_quantities_do_not_leave_dust():
    txns = [buy("A", D(2025, 4, 2), 0.3, 30.0), sell("A", D(2025, 4, 3), 0.1, 11.0, row=2),
            sell("A", D(2025, 4, 4), 0.2, 22.0, row=3)]
    res = run_fifo(txns, [], Q[:1], {})
    assert res.quarters[0].closing_quantity == 0 and not res.held


def test_empty_input_returns_empty_result():
    res = run_fifo([], [], Q, {})
    assert (res.realised, res.quarters, res.closing, res.held) == ([], [], [], {})
