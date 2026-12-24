"""Validation that produces flags (I2, K7, CH1, O2)."""
from __future__ import annotations

from .models import BUY, OTHER, SELL, Flag, Lot, Txn
from .rules import cost_net, proceeds_net


def check_txn(t: Txn) -> list[Flag]:
    def hold(kind: str) -> Flag:
        return Flag(kind, t.security, t.date, f"statement row {t.source_row}", holds=True)

    if t.side == OTHER:
        return [hold("corporate action, needs a ruling")]
    flags = []
    if t.quantity is None or not t.quantity > 0:
        flags.append(hold("quantity blank, zero or unreadable"))
    if t.settlement_amount is None:
        flags.append(hold("settlement amount blank or unreadable"))
    if t.price is None:
        flags.append(hold("price blank or unreadable"))
    if t.stt is None:
        flags.append(hold("STT blank or unreadable"))
    if not t.description.strip():
        flags.append(hold("description blank"))
    return flags


def check_lot(l: Lot) -> list[Flag]:
    flags = []
    if l.purchase_date is None:
        flags.append(Flag("opening lot has no purchase date", l.security, holds=True))
    if l.unit_cost is None or l.quantity is None:
        flags.append(Flag("opening lot has no cost or quantity", l.security, l.purchase_date, holds=True))
    return flags


def check_settlement(t: Txn, tolerance: float = 1.0) -> Flag | None:
    if None in (t.quantity, t.price, t.settlement_amount, t.brokerage_per_unit):
        return None
    sign = 1 if t.side == BUY else -1
    expected = t.quantity * (t.price + sign * t.brokerage_per_unit)
    used = cost_net(t) if t.side == BUY else proceeds_net(t)
    if abs(expected - used) <= tolerance:
        return None
    return Flag("settlement amount differs from price and brokerage", t.security, t.date,
                f"statement row {t.source_row}, difference {used - expected:.2f}")


def same_day_pairs(txns: list[Txn]) -> list[Flag]:
    sides: dict = {}
    for t in txns:
        sides.setdefault((t.security, t.date), set()).add(t.side)
    return [Flag("buy and sell on the same day (buy processed first)", sec, date)
            for (sec, date), found in sides.items() if {BUY, SELL} <= found]
