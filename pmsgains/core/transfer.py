"""Corrections for shares moved into a PMS: real purchase dates and rates, PMS entry date kept."""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping

from .models import Lot, Transfer


def queue_order(lot: Lot) -> tuple:
    """Sale order. Lots sharing a date (rows of one transfer) go oldest purchase first."""
    return lot.order_date or lot.purchase_date, lot.purchase_date


def apply(lot: Lot, corrections: Mapping[tuple[str, dt.date], Transfer]) -> list[Lot]:
    """The lots that replace this one. A lot already corrected in an earlier quarter is left as it is."""
    fix = corrections.get((lot.source, lot.purchase_date))
    if fix is None or lot.entry_date is not None:
        return [lot]
    entered = lot.purchase_date
    if fix.order_by not in ("entry", "purchase"):
        raise ValueError(f"unknown sale order: {fix.order_by}")
    if any(r.quantity <= 0 or r.rate < 0 or r.bought > entered for r in fix.rows):
        raise ValueError("each row needs shares above zero, a rate, and a purchase date on or before "
                         f"{entered:%d %b %Y}")
    if abs(sum(r.quantity for r in fix.rows) - lot.quantity) > 0.001:
        raise ValueError(f"the rows must add up to {lot.quantity:g} shares")
    return [Lot(lot.security, r.bought, r.quantity, r.rate, source=lot.source, entry_date=entered,
                order_date=entered if fix.order_by == "entry" else r.bought) for r in fix.rows]
