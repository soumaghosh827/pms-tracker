import datetime as dt

from pmsgains.core.engine import run_quarters
from pmsgains.core.models import OTHER, Lot, Txn
from pmsgains.core.quarters import fy_quarters


def test_bonus_adds_zero_cost_lot_dated_on_bonus_date():
    day = dt.date(2026, 9, 11)
    opening = [Lot("x", dt.date(2025, 1, 1), 10, 100.0)]
    bonus = Txn("x", day, OTHER, 10, 0.0, None, description="Bonus")
    result = run_quarters([bonus], opening, fy_quarters(2026)[1:2], {})
    assert not result.held
    assert [(l.purchase_date, l.quantity, l.unit_cost) for l in result.closing] == [
        (dt.date(2025, 1, 1), 10, 100.0), (day, 10, 0.0)]
