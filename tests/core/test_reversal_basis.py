import pytest

from pmsgains.core.engine import run_quarters
from pmsgains.core.models import Split
from pmsgains.core.quarters import fy_quarters

from .helpers import D, buy, lot, sell

Q2 = fy_quarters(2026)[1:2]
MAR, JUN = D(2026, 3, 31), D(2026, 6, 30)
RATES = {("x", MAR): 120.0, ("x", JUN): 150.0, ("x", D(2026, 9, 30)): 170.0}
OLD = D(2025, 1, 1)


def run(txns, opening, basis, **kw):
    return run_quarters(txns, opening, Q2, RATES, reversal_basis=basis, **kw).quarters[0]


@pytest.mark.parametrize("basis, expected", [("quarter", 500.0), ("year", 200.0)])
def test_reversal_uses_the_chosen_rate(basis, expected):
    row = run([sell("x", D(2026, 8, 1), 10, 1600)], [lot("x", OLD, 10, 100.0)], basis)
    assert row.reversal == expected


def test_year_basis_does_not_reverse_lots_bought_after_march():
    txns = [sell("x", D(2026, 8, 1), 10, 1600)]
    assert run(txns, [lot("x", D(2026, 5, 1), 10, 100.0)], "year").reversal == 0.0


def test_year_basis_leaves_balance_and_movement_alone():
    args = ([sell("x", D(2026, 8, 1), 4, 640)], [lot("x", OLD, 10, 100.0)])
    year, quarter = run(*args, "year"), run(*args, "quarter")
    assert (year.notional_closing, year.notional_movement) == (quarter.notional_closing, quarter.notional_movement)


def test_year_basis_restates_march_rate_for_an_earlier_split():
    row = run([sell("x", D(2026, 8, 1), 20, 1600)], [lot("x", OLD, 20, 50.0)], "year",
              splits=[Split("x", D(2026, 5, 1), 2)])
    assert row.reversal == 20 * (60.0 - 50.0)


def test_unknown_basis_is_rejected():
    with pytest.raises(ValueError):
        run([], [], "month")
