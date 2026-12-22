"""Holding period, classification, net amounts and duplicates (H1, I1, I5, CH3)."""
from __future__ import annotations

import calendar
import datetime as dt
import re

from .models import BUY, OTHER, SELL, Txn

_CORPORATE = re.compile(r"buy\s*back|bonus|split|dividend|reinvest|security\s*out|merger|demerger|rights|transfer")
_BUY = re.compile(r"\bbuy\b|purchase|\bbought\b")
_SELL = re.compile(r"\bsell\b|\bsale\b|\bsold\b")


def add_months(d: dt.date, n: int) -> dt.date:
    year, month = divmod(d.year * 12 + d.month - 1 + n, 12)
    month += 1
    return dt.date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def is_long(buy: dt.date, sale: dt.date, months: int = 12) -> bool:
    return sale > add_months(buy, months)


def classify(description: str) -> str:
    d = description.strip().lower()
    if _CORPORATE.search(d):
        return OTHER
    if _BUY.search(d):
        return BUY
    if _SELL.search(d):
        return SELL
    return OTHER


def cost_net(t: Txn) -> float:
    return t.settlement_amount - t.stt


def proceeds_net(t: Txn) -> float:
    return t.settlement_amount + t.stt


def dedup(txns: list[Txn]) -> tuple[list[Txn], list[Txn]]:
    seen: set = set()
    kept: list[Txn] = []
    dropped: list[Txn] = []
    for t in txns:
        key = (t.security, t.date, t.description, t.quantity, t.price)
        (dropped if key in seen else kept).append(t)
        seen.add(key)
    return kept, dropped
