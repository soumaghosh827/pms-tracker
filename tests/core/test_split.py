import datetime as dt

from pmsgains.core.engine import run_quarters
from pmsgains.core.models import SELL, Lot, Split, Txn
from pmsgains.core.quarters import fy_quarters

Q2 = fy_quarters(2026)[1:2]
OLD, DAY = dt.date(2025, 1, 1), dt.date(2026, 8, 1)


def test_split_changes_quantity_and_cost_but_not_date():
    res = run_quarters([], [Lot("x", OLD, 100, 1000.0)], Q2, {}, splits=[Split("x", DAY, 5)])
    assert [(l.purchase_date, l.quantity, l.unit_cost) for l in res.closing] == [(OLD, 500, 200.0)]


def test_sale_after_split_and_reversal_use_restated_figures():
    sale = Txn("x", dt.date(2026, 9, 1), SELL, 150, 600.0, 90000.0, description="Sell")
    rates = {("x", Q2[0].prev_rate_date): 1200.0}
    res = run_quarters([sale], [Lot("x", OLD, 100, 1000.0)], Q2, rates, splits=[Split("x", DAY, 2)])
    assert res.quarters[0].ltcg == 150 * (600 - 500)
    assert res.quarters[0].reversal == 150 * (600 - 500)
    assert res.quarters[0].closing_quantity == 50
