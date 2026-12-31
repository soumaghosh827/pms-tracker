"""Dedup, checks, then FIFO (I2, I5, K7)."""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import replace

from .checks import check_lot, check_settlement, check_txn, same_day_pairs
from .fifo import run_fifo
from .models import BUY, OTHER, EngineResult, Flag, Lot, QuarterSpec, Split, Transfer, Txn
from .rules import dedup


def bonus_as_buy(t: Txn) -> Txn:
    """Bonus shares: a new lot at zero cost, dated on the bonus date."""
    if t.side == OTHER and t.description.strip().lower() == "bonus":
        return replace(t, side=BUY, price=0.0, settlement_amount=0.0, stt=0.0)
    return t


def run_quarters(txns: list[Txn], opening: list[Lot], quarters: list[QuarterSpec],
                 rates: Mapping[tuple[str, dt.date], float],
                 keep_duplicates: bool = False, long_months: int = 12, splits: list[Split] | None = None,
                 reversal_basis: str = "quarter", separate: frozenset[int] = frozenset(),
                 corrections: Mapping[tuple[str, dt.date], Transfer] | None = None) -> EngineResult:
    txns = [bonus_as_buy(t) for t in txns]
    kept, dropped = dedup(txns)
    if keep_duplicates:
        kept = txns
    else:  # separate: statement rows the user confirmed as real trades
        kept = kept + [t for t in dropped if t.source_row in separate]
    flags = [Flag("exact duplicate row " + ("KEPT" if keep_duplicates or t.source_row in separate else "excluded"),
                  t.security, t.date, f"statement row {t.source_row}") for t in dropped]

    start, end = quarters[0].start, quarters[-1].end
    first = quarters[0].end
    year = first.year - (first.month < 4)
    fy_first, fy_last = dt.date(year, 4, 1), dt.date(year + 1, 3, 31)

    clean: list[Txn] = []
    for t in kept:
        if not fy_first <= t.date <= fy_last:
            flags.append(Flag("date outside the financial year", t.security, t.date,
                              f"statement row {t.source_row}", holds=True))
            continue
        if not start < t.date <= end:
            continue
        found = check_txn(t)
        if found:
            flags += found
            continue
        clean.append(t)
        mismatch = check_settlement(t)
        if mismatch:
            flags.append(mismatch)
    for l in opening:
        flags += check_lot(l)
    flags += same_day_pairs(clean)

    held: dict[str, set[str]] = {}
    for f in flags:
        if f.holds:
            held.setdefault(f.security, set()).add(f.kind)
    result = run_fifo(clean, opening, quarters, rates, pre_held=set(held), long_months=long_months,
                      splits=splits, reversal_basis=reversal_basis, corrections=corrections)
    result.held.update(held)
    result.flags = flags + result.flags
    return result

