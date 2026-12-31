"""FIFO matching, realised and notional gain, reversal (G1-G4, H1, O2, K1, N1-N4, K8)."""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace

from .models import BUY, EngineResult, Flag, Lot, QuarterRow, QuarterSpec, RealisedLine, Split, Transfer, Txn
from .rules import cost_net, is_long, proceeds_net
from .transfer import apply, queue_order

EPS = 1e-9
OVERSELL = "oversell: sale larger than quantity held"


def _notional(lots: list[Lot], rate: float | None) -> float | None:
    if not lots:
        return 0.0
    if rate is None:
        return None
    return sum(l.remaining * (rate - l.unit_cost) for l in lots)


def _split(lots: list[Lot], ratio: float, day: dt.date) -> None:
    """More shares, lower cost per share, same total cost and purchase date."""
    for l in lots:
        l.quantity *= ratio
        l.remaining *= ratio
        l.unit_cost /= ratio
        l.source += f"; split x{ratio:g} on {day}"


def run_fifo(txns: list[Txn], opening: list[Lot], quarters: list[QuarterSpec],
             rates: Mapping[tuple[str, dt.date], float],
             pre_held: frozenset[str] | set[str] = frozenset(), long_months: int = 12, splits: list[Split] | None = None,
             reversal_basis: str = "quarter", corrections: Mapping[tuple[str, dt.date], Transfer] | None = None) -> EngineResult:
    """reversal_basis: "quarter" reverses at the previous quarter-end rate, "year" at the 31 Mar rate."""
    if reversal_basis not in ("quarter", "year"):
        raise ValueError(f"unknown reversal basis: {reversal_basis}")
    result = EngineResult(held={s: {"held before matching"} for s in pre_held})
    lots_by: defaultdict[str, list[Lot]] = defaultdict(list)
    txns_by: defaultdict[str, list[Txn]] = defaultdict(list)
    corrections = corrections or {}
    for l in opening:
        lots_by[l.security] += apply(l, corrections)
    for t in txns:
        txns_by[t.security].append(t)

    for sec in sorted(set(lots_by) | set(txns_by) | set(pre_held)):
        original = lots_by.get(sec, [])
        if sec in pre_held:
            result.closing += [replace(l) for l in original]
            continue
        # Copies, kept in sale order. The sort is stable, so ties keep arrival order.
        book = sorted((replace(l) for l in original), key=queue_order)
        events = sorted(txns_by.get(sec, []), key=lambda t: (t.date, t.side != BUY, t.source_row))
        lines: list[RealisedLine] = []
        rows: list[QuarterRow] = []
        needed: set[tuple[str, dt.date]] = set()
        short: Flag | None = None

        for q in quarters:
            r0 = rates.get((sec, q.prev_rate_date))
            r1 = rates.get((sec, q.rate_date))
            if book:
                needed.add((sec, q.prev_rate_date))
            previous = _notional(book, r0)
            # What a sale reverses: lots held on base_date, valued at base_rate.
            base_date, base_rate = q.start, r0
            if reversal_basis == "year":
                base_date = dt.date(q.end.year - (q.end.month < 4), 3, 31)
                base_rate = rates.get((sec, base_date))
                for s in splits or []:  # splits since 31 Mar, before this quarter
                    if s.security == sec and base_date < s.date <= q.start and base_rate is not None:
                        base_rate /= s.ratio
                if any((l.entry_date or l.purchase_date) <= base_date for l in book):
                    needed.add((sec, base_date))
            due = sorted((s for s in splits or [] if s.security == sec and q.start < s.date <= q.end),
                         key=lambda s: s.date)
            ltcg = stcg = 0.0
            reversal: float | None = 0.0

            for t in events:
                if not q.start < t.date <= q.end:
                    continue
                # A split applies before that day's trades. The earlier rate is restated to match.
                while due and due[0].date <= t.date:
                    split = due.pop(0)
                    ratio = split.ratio
                    _split(book, ratio, split.date)
                    base_rate = None if base_rate is None else base_rate / ratio
                if t.side == BUY:
                    bought = Lot(sec, t.date, t.quantity, cost_net(t) / t.quantity, source=t.source)
                    book += apply(bought, corrections)
                    book.sort(key=queue_order)
                    continue
                price, need = proceeds_net(t) / t.quantity, t.quantity
                total = sum(l.remaining for l in book)
                for l in book:
                    if need <= EPS:
                        break
                    take = min(need, l.remaining)
                    if take <= EPS:
                        continue
                    gain = take * (price - l.unit_cost)
                    long_term = is_long(l.purchase_date, t.date, long_months)
                    if long_term:
                        ltcg += gain
                    else:
                        stcg += gain
                    line_reversal = None
                    if (l.entry_date or l.purchase_date) <= base_date:
                        if base_rate is None:
                            reversal = None
                        else:
                            line_reversal = take * (base_rate - l.unit_cost)
                            if reversal is not None:
                                reversal += line_reversal
                    lines.append(RealisedLine(sec, q.label, l.purchase_date, t.date, take, l.unit_cost, price,
                                              gain, "LTCG" if long_term else "STCG", line_reversal,
                                              l.source, t.source, held=l.remaining, total_held=total))
                    l.remaining -= take
                    need -= take
                if need > EPS:
                    short = Flag(OVERSELL, sec, t.date, f"short by {need:g}", holds=True)
                    break
                book = [l for l in book if l.remaining > EPS]
            if short:
                break

            for s in due:  # splits after the last trade of the quarter
                _split(book, s.ratio, s.date)
            book = [l for l in book if l.remaining > EPS]
            if book:
                needed.add((sec, q.rate_date))
            closing = _notional(book, r1)
            movement = None if closing is None or previous is None else closing - previous
            rows.append(QuarterRow(sec, q.label, ltcg, stcg, sum(l.remaining for l in book),
                                   closing, movement, reversal))

        if short:
            result.flags.append(short)
            result.held[sec] = {"oversell"}
            result.closing += [replace(l) for l in original]
            continue
        result.realised += lines
        result.quarters += rows
        result.rates_needed |= needed
        result.closing += [replace(l, quantity=l.remaining) for l in book if l.remaining > EPS]
    return result
