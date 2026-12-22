import datetime as dt

from pmsgains.core.checks import check_lot, check_settlement, check_txn, same_day_pairs
from pmsgains.core.models import OTHER, Lot, Txn

from .helpers import D, buy, sell


def test_clean_txn_has_no_flags():
    assert check_txn(buy("A", D(2025, 5, 1), 10, 1000.0)) == []


def test_corporate_action_holds_the_security():
    t = Txn("A", D(2025, 5, 1), OTHER, 10, 0.0, 0.0, 0.0, None, "Bonus", 4)
    (f,) = check_txn(t)
    assert f.holds and f.kind == "corporate action, needs a ruling"


def test_blank_fields_hold():
    t = Txn("A", D(2025, 5, 1), "buy", 0, None, None, 0.0, None, "", 5)
    kinds = {f.kind for f in check_txn(t)}
    assert kinds == {"quantity blank, zero or unreadable", "settlement amount blank or unreadable",
                     "price blank or unreadable", "description blank"}


def test_opening_lot_without_date_or_cost_holds():
    kinds = {f.kind for f in check_lot(Lot("A", None, 5, None))}
    assert kinds == {"opening lot has no purchase date", "opening lot has no cost or quantity"}
    assert check_lot(Lot("A", D(2025, 1, 1), 5, 10.0)) == []


def test_settlement_check_flags_only_beyond_one_rupee():
    ok = Txn("A", D(2025, 5, 1), "buy", 10, 100.0, 1005.0, 0.0, 0.5, "Buy", 1)  # 10*100 + 10*0.5
    assert check_settlement(ok) is None
    bad = Txn("A", D(2025, 5, 1), "buy", 10, 100.0, 1012.0, 0.0, 0.5, "Buy", 2)  # 7 above 1005
    f = check_settlement(bad)
    assert f.kind == "settlement amount differs from price and brokerage" and not f.holds


def test_same_day_buy_and_sell_is_flagged_not_held():
    flags = same_day_pairs([buy("A", D(2025, 5, 1), 5, 500.0), sell("A", D(2025, 5, 1), 5, 600.0)])
    assert len(flags) == 1 and not flags[0].holds
