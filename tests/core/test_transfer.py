import pytest

from pmsgains.core.engine import run_quarters
from pmsgains.core.models import Lot, Transfer, TransferRow
from pmsgains.core.quarters import fy_quarters

from .helpers import D, buy, sell

Q1, Q2 = fy_quarters(2026)[:2]
MAR = D(2026, 3, 31)
ENTERED, BOUGHT = D(2025, 6, 1), D(2019, 3, 10)


def pms_lot(quantity=100, day=ENTERED, unit=250.0, source="moved"):
    return Lot("X", day, quantity, unit, source=source)


def fix(*rows, order_by="entry", source="moved", entered=ENTERED):
    return {(source, entered): Transfer(tuple(TransferRow(*r) for r in rows), order_by)}


def run(opening, txns, corrections=None, quarter=Q1):
    rates = {("X", day): 280.0 for day in (MAR, Q1.end, Q2.end)}
    return run_quarters(txns, opening, [quarter], rates, reversal_basis="year", corrections=corrections)


SALE = [sell("X", D(2026, 4, 15), 100, 30000)]


def test_without_a_correction_the_pms_figures_are_used():
    line, = run([pms_lot()], SALE).realised
    assert (line.gain, line.term) == (5000, "STCG")


def test_correction_changes_cost_and_term():
    line, = run([pms_lot()], SALE, fix((BOUGHT, 100, 210.0))).realised
    assert (line.purchase_date, line.cost_per_unit, line.gain, line.term) == (BOUGHT, 210, 9000, "LTCG")


@pytest.mark.parametrize("order_by, sold_cost", [("entry", 240), ("purchase", 210)])
def test_chosen_date_decides_which_shares_are_sold_first(order_by, sold_cost):
    other = pms_lot(day=D(2025, 5, 1), unit=240.0, source="pms buy")
    result = run([other, pms_lot()], SALE, fix((BOUGHT, 100, 210.0), order_by=order_by))
    assert [x.cost_per_unit for x in result.realised] == [sold_cost]


def test_rows_are_sold_oldest_purchase_first():
    rows = fix((D(2021, 1, 1), 60, 220.0), (BOUGHT, 40, 210.0))
    result = run([pms_lot()], SALE, rows)
    assert [(x.purchase_date, x.quantity) for x in result.realised] == [(BOUGHT, 40), (D(2021, 1, 1), 60)]


def test_dates_stay_on_the_lot_into_the_next_quarter():
    part = [sell("X", D(2026, 4, 15), 30, 9000)]
    rows = fix((BOUGHT, 100, 210.0))
    carried = run([pms_lot()], part, rows).closing
    assert [(x.purchase_date, x.entry_date, x.quantity) for x in carried] == [(BOUGHT, ENTERED, 70)]
    line, = run(carried, [sell("X", D(2026, 7, 15), 70, 21000)], rows, quarter=Q2).realised
    assert (line.quantity, line.cost_per_unit, line.term) == (70, 210, "LTCG")


def test_transfer_read_as_a_buy_in_the_quarter_is_corrected_and_gets_no_reversal():
    txns = [buy("X", D(2026, 4, 10), 100, 25000, source="moved"),
            sell("X", D(2026, 4, 15), 100, 30000)]
    line, = run([], txns, fix((BOUGHT, 100, 210.0), entered=D(2026, 4, 10))).realised
    assert (line.gain, line.term, line.reversal) == (9000, "LTCG", None)


def test_reversal_follows_the_pms_date():
    line, = run([pms_lot()], SALE, fix((BOUGHT, 100, 210.0))).realised
    assert line.reversal == 100 * (280 - 210)


@pytest.mark.parametrize("rows, order_by", [
    (((BOUGHT, 90, 210.0),), "entry"),  # does not add up to the PMS shares
    (((D(2025, 7, 1), 100, 210.0),), "entry"),  # bought after it entered the PMS
    (((BOUGHT, 110, 210.0), (BOUGHT, -10, 210.0)), "entry"),
    (((BOUGHT, 100, -1.0),), "entry"),
    (((BOUGHT, 100, 210.0),), "other"),
])
def test_impossible_corrections_are_refused(rows, order_by):
    with pytest.raises(ValueError):
        run([pms_lot()], SALE, fix(*rows, order_by=order_by))
