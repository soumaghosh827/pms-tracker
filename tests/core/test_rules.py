import datetime as dt

from pmsgains.core.models import BUY, OTHER, SELL, Txn
from pmsgains.core.rules import add_months, classify, cost_net, dedup, is_long, proceeds_net

D = dt.date


def test_add_months_clamps_month_end():
    assert add_months(D(2024, 2, 29), 12) == D(2025, 2, 28)


def test_long_term_needs_more_than_12_months():
    assert is_long(D(2024, 5, 10), D(2025, 5, 10)) is False
    assert is_long(D(2024, 5, 10), D(2025, 5, 11)) is True


def test_long_term_leap_day_boundary():
    assert is_long(D(2024, 2, 29), D(2025, 2, 28)) is False
    assert is_long(D(2024, 2, 29), D(2025, 3, 1)) is True


def test_classify():
    assert classify("Buy") == BUY
    assert classify("SELL ") == SELL
    for d in ("Buyback shares", "Dividend reinvest", "Security out", "Bonus", "", "gibberish"):
        assert classify(d) == OTHER


def test_net_amounts_use_settlement_amount_and_stt():
    b = Txn("A", D(2025, 5, 1), BUY, 10, 100.0, 1001.0, 1.0)
    s = Txn("A", D(2025, 6, 1), SELL, 10, 100.0, 999.0, 1.0)
    assert cost_net(b) == 1000.0
    assert proceeds_net(s) == 1000.0


def test_dedup_drops_exact_repeats_and_reports_them():
    t = Txn("A", D(2025, 5, 1), BUY, 10, 100.0, 1000.0, 0.0, None, "Buy", 1)
    kept, dropped = dedup([t, t, Txn("A", D(2025, 5, 2), BUY, 10, 100.0, 1000.0, 0.0, None, "Buy", 3)])
    assert len(kept) == 2 and len(dropped) == 1
