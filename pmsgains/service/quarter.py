"""One quarter run, shared by the command line and the app. No printing; stops raise Stopped."""
from __future__ import annotations

import csv
import datetime as dt
import os
import re
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from pmsgains.core.engine import run_quarters
from pmsgains.core.models import BUY, OTHER, SELL, Lot, QuarterSpec, Split, Transfer, Txn
from pmsgains.core.quarters import fy_quarters
from pmsgains.core.rules import cost_net, dedup, proceeds_net
from pmsgains.core.transfer import apply
from pmsgains.ledger.appraisal import is_cash, read_appraisal
from pmsgains.ledger.mapper import load
from pmsgains.ledger.register import Register, key
from pmsgains.review import write_review

AMOUNT_GAP = 0.01  # settlement amount may differ from quantity x price by brokerage and STT only


class Stopped(Exception):
    """The run cannot continue. The message starts with STOPPED:"""

    def __init__(self, message, names=()):
        super().__init__(message)
        self.names = tuple(names)  # unconfirmed security names, for the app to ask about


@dataclass(frozen=True)
class QuarterRequest:
    opening: str
    statement: str
    out: str
    fy: int  # 2026 means 2026-27
    quarter: int
    rates: tuple[str, ...] = ()
    register: str | None = None
    aliases: str | None = None
    actions: str | None = None
    basis: str = "year"
    appraisal: str | None = None
    choices: str | None = None
    extra: Callable[[QuarterSpec, Callable[[str], str]], list[Txn]] | None = None  # rows not in the statement
    separate: frozenset[int] = frozenset()  # repeated statement rows confirmed as separate trades
    same: frozenset[int] = frozenset()  # repeated statement rows confirmed as one trade listed twice
    corrections: Mapping[tuple[str, dt.date], Transfer] | None = None  # transferred shares


@dataclass(frozen=True)
class QuarterReport:
    start: dt.date
    end: dt.date
    trades: int
    bonus_rows: int
    new_names: int
    completed: int
    lots: int
    trail_lines: int
    ltcg: float
    stcg: float
    notional_start: float | None
    notional_end: float | None
    movement: float | None
    reversal: float | None
    checks: tuple[tuple[str, int], ...]
    status: str  # "passed", "failed" or "unchecked" (no appraisal)
    review: str  # path of the review page


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def to_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        t = v.strip()
        for f in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d/%m/%y"):
            try:
                return dt.datetime.strptime(t, f).date()
            except ValueError:
                pass
    return None


def num(v):
    """float or None."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        t = v.strip().replace(",", "")
        if not t:
            return None
        neg = t.startswith("(") and t.endswith(")")
        t = t.strip("()")
        try:
            x = float(t)
        except ValueError:
            return None
        return -x if neg else x
    return None


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def load_rates(paths, name_of=norm):
    rates = {}
    for path in paths:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                rates[(name_of(r["security"]), to_date(r["rate_date"]))] = num(r["rate"])
    return rates


def total(values):
    """Sum, or None when any value is missing (a missing rate is never zero)."""
    values = list(values)
    return None if None in values else sum(values)


def money(value):
    return "not available" if value is None else f"{value:,.2f}"


def load_actions(path, base):
    """CSV: security,type,date,value. Bonus value = shares received; split value = new shares per old."""
    bonus, splits = [], []
    for i, r in enumerate(read(path) if path else [], start=2):
        sec, day, value = base(r["security"]), to_date(r["date"]), num(r["value"])
        kind = r["type"].strip().lower()
        if day is None or not value or kind not in ("bonus", "split"):
            raise Stopped(f"STOPPED: actions row {i} is not readable")
        if kind == "split":
            splits.append(Split(sec, day, value))
        else:
            bonus.append(Txn(sec, day, OTHER, value, 0.0, 0.0, 0.0, None, "Bonus", 100000 + i,
                             r.get("source") or f"actions file row {i}"))
    return bonus, splits


def balance(lots, txns, splits, res, held):
    """Independent roll-forward: securities whose quantity or gain does not add up."""
    bad = {}
    for sec in {x.security for x in lots + txns} - held:
        own = [l for l in lots if l.security == sec]
        qty = sum(l.quantity for l in own)
        cost = sum(l.quantity * l.unit_cost for l in own)
        sales = 0.0
        events = [(s.date, 0, s) for s in splits if s.security == sec]
        events += [(t.date, 1, t) for t in txns if t.security == sec]
        for _, order, e in sorted(events, key=lambda x: (x[0], x[1])):
            if order == 0:
                qty *= e.ratio
            elif e.side == SELL:
                qty -= e.quantity
                sales += proceeds_net(e)
            else:  # buy or bonus
                qty += e.quantity
                cost += cost_net(e) if e.side == BUY else 0.0
        left = [l for l in res.closing if l.security == sec]
        gain = sum(r.ltcg + r.stcg for r in res.quarters if r.security == sec)
        if abs(qty - sum(l.quantity for l in left)) > 0.001:
            bad[sec] = "quantity does not add up"
        elif abs(sales - (cost - sum(l.quantity * l.unit_cost for l in left)) - gain) > 1.0:
            bad[sec] = "gain does not equal sales minus cost used"
    return bad


def run_quarter(a: QuarterRequest) -> QuarterReport:
    same = {norm(r["alias"]): norm(r["base"]) for r in read(a.aliases)} if a.aliases else {}
    names = {}

    register = Register.load(a.register) if a.register else None
    unknown = set()

    def group(name):
        if register is None:
            return same.get(norm(name), norm(name))
        return register.main_key(name) or key(name)

    seen = {}

    def base(name):
        sec = group(name)
        seen[name] = register.find(name) if register else None
        if register and register.find(name) is None:
            unknown.add(name)
        names.setdefault(sec, name)
        return sec

    q = fy_quarters(a.fy)[a.quarter - 1]
    lots, carried = [], set()
    for i, r in enumerate(read(a.opening), start=2):
        if r["status"] == "ok" and not (r["purchase_date"] or r["quantity"] or r["cost_per_unit"]):
            continue  # fully sold: no lot left
        sec = base(r["security"])
        if r["status"] != "ok":
            carried.add(sec)
        lots.append(Lot(sec, to_date(r["purchase_date"]), num(r["quantity"]), num(r["cost_per_unit"]),
                        source=r.get("source") or f"{os.path.basename(a.opening)} row {i}",
                        entry_date=to_date(r.get("entry_date")), order_date=to_date(r.get("order_date"))))

    rates = {}
    for (sec, day), rate in load_rates(a.rates, str).items():
        at = (group(sec), day)
        if at in rates and abs(rates[at] - rate) > 0.01:
            raise Stopped("STOPPED: two different rates for one security and date (check aliases)")
        rates[at] = rate

    app_qty, app_cost, price, decide = defaultdict(float), defaultdict(float), {}, []
    chosen = {base(r["security"]): num(r["rate"]) for r in read(a.choices)} if a.choices else {}
    for r in read_appraisal(a.appraisal) if a.appraisal else []:
        if is_cash(r["name"]):
            continue
        sec = base(r["name"])
        app_qty[sec] += r["qty"]
        app_cost[sec] += r["cost"] or 0.0
        if sec in price and abs(price[sec] - r["price"]) > 0.01:
            decide.append((sec, f"two appraisal prices: {price[sec]} and {r['price']}"))
        price[sec] = r["price"]
    for sec, new in price.items():
        old = rates.get((sec, q.end))
        if old is not None and abs(old - new) > 0.01 and sec not in chosen:
            decide.append((sec, f"rate differs: appraisal {new}, rate file {old} (appraisal used for now)"))
        rates[(sec, q.end)] = new
    rates.update({(sec, q.end): v for sec, v in chosen.items()})

    trades, problems = load(a.statement)
    trades = [replace(t, security=base(t.security)) for t in trades]
    bonus, splits = load_actions(a.actions, base)
    if a.extra:
        bonus += a.extra(q, base)
    txns = trades + [t for t in bonus if q.start < t.date <= q.end]
    if unknown:
        os.makedirs(a.out, exist_ok=True)
        write(os.path.join(a.out, "names_to_confirm.csv"),
              ["name", "same_as", "suggestion_1", "suggestion_2", "suggestion_3"],
              [[n, "", *(f"{i} {s}" for i, s in register.suggest(n))] for n in sorted(unknown)])
        near = [[n, ", ".join(f"{i} {s}" for i, s in register.suggest(n))] for n in sorted(unknown)]
        action = "Fill same_as in names_to_confirm.csv, then run security_register.py confirm"
        write_review(os.path.join(a.out, f"q{a.quarter}_review.html"),
                     f"{q.start + dt.timedelta(1):%d %b} to {q.end:%d %b %Y}",
                     [(1, n, "name not in the register", action) for n, _ in near], [],
                     [("every security name is confirmed", "The run stops until each name has an ID.",
                       len(near), ["Name as written", "Closest matches"], near)], [])
        raise Stopped(f"STOPPED: {len(unknown)} names are not in the register. "
                 f"See q{a.quarter}_review.html. Fill same_as in names_to_confirm.csv (an ID, or new), "
                 "then run security_register.py confirm.", sorted(unknown))

    corrections = a.corrections or {}
    bought = {(t.source, t.date) for t in trades if t.side == BUY}
    for source, day in corrections:
        if q.start < day <= q.end and (source, day) not in bought:
            raise Stopped(f"STOPPED: a purchase you corrected, dated {day:%d %b %Y}, was not found in this "
                          "statement. Remove that correction, then run again.")
    try:
        res = run_quarters([t for t in txns if t.security not in carried],
                           [l for l in lots if l.security not in carried], [q], rates,
                           splits=splits, reversal_basis=a.basis, separate=a.separate, corrections=corrections)
        fixed = [x for l in lots if l.security not in carried for x in apply(l, corrections)]
    except ValueError as e:
        raise Stopped(f"STOPPED: a correction does not fit the PMS figures: {e}") from e
    corrected = {l.security for l in fixed if l.entry_date} | {
        t.security for t in trades if (t.source, t.date) in corrections}
    held = set(res.held) | carried
    closing = [l for l in res.closing if l.security not in carried] + [l for l in lots if l.security in carried]
    rows = res.quarters

    outside = [t for t in trades if not q.start < t.date <= q.end]
    odd = [t for t in trades if t.quantity and t.price and t.settlement_amount is not None
           and abs(t.settlement_amount - t.quantity * t.price) > AMOUNT_GAP * t.quantity * t.price]
    inside = [t for t in txns if q.start < t.date <= q.end and t.security not in carried
              and t.quantity and t.settlement_amount is not None and t.source_row not in a.same]
    inside = [replace(t, side=BUY, price=0.0, settlement_amount=0.0, stt=0.0)
              if t.side == OTHER and t.description.strip().lower() == "bonus" else t for t in inside]
    def at_your_cost(t):  # a corrected purchase costs what you entered, not what the statement shows
        fix = corrections.get((t.source, t.date)) if t.side == BUY else None
        if fix is None:
            return t
        return replace(t, settlement_amount=sum(r.quantity * r.rate for r in fix.rows), stt=0.0)

    bad = balance(fixed, [at_your_cost(t) for t in inside if t.side != OTHER],
                  [s for s in splits if q.start < s.date <= q.end], res, held)
    missing = [r.security for r in rows if None in (r.notional_closing, r.notional_movement, r.reversal)]
    new = {t.security for t in txns} - {l.security for l in lots}

    checks = [("statement rows that could not be read", len(problems)),
              ("trades dated outside the quarter", len(outside)),
              ("amounts far from quantity x price", len(odd)),
              ("securities held back", len(held)),
              ("securities that do not balance", len(bad)),
              ("securities missing a rate", len(missing))]

    have = defaultdict(float)
    cost = defaultdict(float)
    for l in closing:
        have[l.security] += l.quantity or 0.0
        cost[l.security] += (l.quantity or 0.0) * (l.unit_cost or 0.0)
    items, differ = [], []
    if a.appraisal:
        differ = [s for s in set(have) | set(app_qty) if abs(have.get(s, 0) - app_qty.get(s, 0)) > 0.001]
        items += [(1, names[s], f"quantity: app {have.get(s, 0):,.3f}, appraisal {app_qty.get(s, 0):,.3f}",
                   "Look for a missed trade, bonus or split") for s in differ]
        items += [(4, names[s], f"cost: app {cost[s]:,.2f}, appraisal {app_cost[s]:,.2f}"
                   + (" (includes your correction)" if s in corrected else ""), "Open the lots if material")
                  for s in app_cost if s not in differ and abs(cost[s] - app_cost[s]) > 1]
        checks.append(("appraisal quantity differences", len(differ)))
        checks.append(("rates to decide", len(decide)))
    else:
        items.append((1, "All", "not checked against an appraisal", "Run again with --appraisal"))
    items += [(1, "Statement", x, "Check the extracted row") for x in problems]
    items += [(1, names[s], "; ".join(sorted(res.held.get(s, {"held earlier"}))), "Resolve, then run again")
              for s in held]
    items += [(1, names[s], why, "Check its trades") for s, why in bad.items()]
    items += [(1, names[s], "rate missing", "Add the rate") for s in missing]
    items += [(2, names[s], why, "Put your rate in the choices file") for s, why in decide]
    items += [(3, names[t.security], f"{why}, statement row {t.source_row}", "Check against the PDF")
              for why, group_ in (("dated outside the quarter", outside), ("amount far from quantity x price", odd))
              for t in group_]
    items += [(4, names[s], "new, not in opening lots", "Confirm it was bought") for s in new]

    os.makedirs(a.out, exist_ok=True)
    own = {sec: [t for t in inside if t.security == sec] for sec in {t.security for t in inside} | set(have)}
    opened = defaultdict(float)
    for l in lots:
        opened[l.security] += l.quantity or 0.0
    ordered = sorted(own, key=lambda s: names[s].lower())
    moves = []
    for s in ordered:
        sold = sum((t.quantity for t in own[s] if t.side == SELL), 0.0)
        added = sum((t.quantity for t in own[s] if t.side == BUY), 0.0)
        moves.append([names[s], opened[s], added, sold, have[s] - opened[s] - added + sold, have[s]])
    held_now = [s for s in ordered if have[s] > 0.001]
    failed_n = dict(checks)
    days = sorted({dt.date(a.fy, 3, 31), q.start, q.end})
    detail = {
        "statement rows that could not be read": (
            "Each trade row needs a date and a security name.", ["Problem"], [[x] for x in problems]),
        "trades dated outside the quarter": (
            f"Compared {len(trades)} trade dates with the quarter.", ["Security", "Date", "Source"],
            [[names[t.security], t.date, t.source] for t in outside]),
        "amounts far from quantity x price": (
            f"Settlement amount within {AMOUNT_GAP:.0%} of quantity x price.",
            ["Security", "Date", "Quantity x price", "Settlement amount", "Source"],
            [[names[t.security], t.date, t.quantity * t.price, t.settlement_amount, t.source]
             for t in trades if t.quantity and t.price and t.settlement_amount is not None]),
        "securities held back": (
            "A security with missing data or an oversell is left out.", ["Security", "Reason"],
            [[names[s], "; ".join(sorted(res.held.get(s, {"held earlier"})))] for s in held]),
        "securities that do not balance": (
            "Recounted quantity and gain separately from the FIFO matching.",
            ["Security", "Opening", "Bought or bonus", "Sold", "Split change", "Closing"], moves),
        "securities missing a rate": (
            "Only securities with a missing rate are listed.", ["Security", *(f"Rate {d:%d %b %Y}" for d in days)],
            [[names[s], *(rates.get((s, d), "not found") for d in days)] for s in missing]),
        "appraisal quantity differences": (
            "Closing quantity compared with the PMS appraisal. Cost is shown for information.",
            ["Security", "App quantity", "Appraisal quantity", "App cost", "Appraisal cost"],
            [[names[s], have.get(s, 0.0), app_qty.get(s, 0.0), cost.get(s, 0.0), app_cost.get(s, 0.0)]
             for s in sorted(set(held_now) | set(app_qty), key=lambda s: names[s].lower())]),
        "rates to decide": (
            "Appraisal price compared with any rate file given for the same date.", ["Security", "Difference"],
            [[names[s], why] for s, why in decide]),
    }
    page_checks = [(label, detail[label][0], n, detail[label][1], detail[label][2])
                   for label, n in failed_n.items()]
    if register:
        page_checks.insert(0, ("every security name is confirmed", "Each spelling is listed in the security register.",
                               0, ["Name as written", "ID"], sorted([n, i] for n, i in seen.items())))
    figures = [("Long-term gain", sum(r.ltcg for r in rows)), ("Short-term gain", sum(r.stcg for r in rows)),
               ("Notional gain", total(r.notional_closing for r in rows)),
               ("Notional reversal", total(r.reversal for r in rows))]
    evidence = [("Realised gain: every lot used, with its source",
                 ["Security", "Sold on", "Quantity", "Sale rate", "Bought on", "Cost", "Gain", "Term",
                  "Sale source", "Buy source"],
                 [[names[x.security], x.sale_date, x.quantity, x.proceeds_per_unit, x.purchase_date, x.cost_per_unit,
                   x.gain, x.term, x.sale_source, x.buy_source] for x in res.realised]),
                ("Notional and reversal by security", ["Security", "Quantity", "Notional", "Movement", "Reversal"],
                 [[names[r.security], r.closing_quantity, r.notional_closing, r.notional_movement, r.reversal]
                  for r in rows])]
    used = [[names[base(r["security"])], r["type"], to_date(r["date"]), num(r["value"]),
             r.get("source") or f"actions file row {i}"]
            for i, r in enumerate(read(a.actions) if a.actions else [], start=2)
            if q.start < to_date(r["date"]) <= q.end]
    if used:
        evidence.append(("Splits and bonuses used, with their source",
                         ["Security", "Type", "Date", "Value", "Source"], used))
    write_review(os.path.join(a.out, f"q{a.quarter}_review.html"),
                 f"{q.start + dt.timedelta(1):%d %b} to {q.end:%d %b %Y}",
                 sorted(items, key=lambda i: (i[0], str(i[1]))), figures, page_checks, evidence)
    write(os.path.join(a.out, f"q{a.quarter}_items.csv"), ["level", "security", "problem", "action"],
          sorted(items, key=lambda i: (i[0], str(i[1]))))
    end = f"{q.end:%d%b%y}".lower()
    write(os.path.join(a.out, f"q{a.quarter}_summary.csv"),
          ["security", "ltcg", "stcg", "closing_quantity", "notional_closing", "notional_movement", "reversal"],
          [[names[r.security], r.ltcg, r.stcg, r.closing_quantity, r.notional_closing, r.notional_movement,
            r.reversal] for r in rows])
    write(os.path.join(a.out, f"closing_{end}.csv"),
          ["security", "purchase_date", "quantity", "cost_per_unit", "status", "source", "entry_date",
           "order_date"],
          [[names[l.security], l.purchase_date, l.quantity, l.unit_cost, "HELD" if l.security in held else "ok",
            l.source, l.entry_date, l.order_date] for l in closing])
    # Purchases as the PMS shows them, before any correction: what the user can correct.
    write(os.path.join(a.out, f"q{a.quarter}_purchases.csv"),
          ["security", "entered", "quantity", "cost_per_unit", "source"],
          [[names[l.security], l.purchase_date, l.quantity, l.unit_cost, l.source] for l in lots
           if not l.entry_date and l.purchase_date and l.quantity and l.unit_cost is not None]
          + [[names[t.security], t.date, t.quantity, cost_net(t) / t.quantity, t.source] for t in inside
             if t.side == BUY and t.source_row < 100000 and t.quantity and t.stt is not None
             and t.description.strip().lower() != "bonus"])
    write(os.path.join(a.out, f"q{a.quarter}_trail.csv"),
          ["security", "sale_date", "quantity", "sale_rate", "sale_source", "purchase_date", "cost_per_unit",
           "buy_source", "gain", "term", "reversal", "held", "total_held"],
          [[names[x.security], x.sale_date, x.quantity, x.proceeds_per_unit, x.sale_source, x.purchase_date,
            x.cost_per_unit, x.buy_source, round(x.gain, 2), x.term,
            None if x.reversal is None else round(x.reversal, 2), x.held, x.total_held] for x in res.realised])
    pool = [t for t in txns if q.start < t.date <= q.end and t.security not in carried]

    def alike(t):
        return (t.security, t.date, t.side, t.quantity, t.price, t.settlement_amount, t.stt)

    again = dedup(pool)[1]  # the second and later copies
    extra_rows = {t.source_row for t in again}
    asking = {alike(t) for t in again if t.source_row not in a.separate | a.same}
    repeats = []
    for number, what in enumerate(sorted(asking, key=str), start=1):
        repeats += [[number, int(t.source_row in extra_rows), names[t.security], t.date, t.side, t.quantity,
                     t.price, t.settlement_amount, t.source_row, t.source] for t in pool if alike(t) == what]
    write(os.path.join(a.out, f"q{a.quarter}_repeats.csv"),
          ["group", "extra", "security", "date", "side", "quantity", "price", "amount", "row", "source"], repeats)
    write(os.path.join(a.out, f"q{a.quarter}_missing_rates.csv"), ["security", "rate_date"],
          sorted([names[s], d] for s, d in res.rates_needed if s not in held and (s, d) not in rates))
    write(os.path.join(a.out, f"q{a.quarter}_checks.csv"), ["security", "issue", "row"],
          [[names[t.security], "dated outside the quarter", t.source_row] for t in outside]
          + [[names[t.security], "amount far from quantity x price", t.source_row] for t in odd]
          + [[names[s], "; ".join(sorted(res.held.get(s, {"held earlier"}))), ""] for s in sorted(held)]
          + [[names[s], why, ""] for s, why in sorted(bad.items())]
          + [[names[s], "rate missing", ""] for s in missing]
          + [[names[s], "new name, not in opening lots", ""] for s in sorted(new)])

    failed = any(n for _, n in checks)
    start = total(None if r.notional_movement is None else r.notional_closing - r.notional_movement for r in rows)
    return QuarterReport(
        q.start, q.end, len(trades), len(txns) - len(trades), len(new), len(rows), len(closing), len(res.realised),
        sum(r.ltcg for r in rows), sum(r.stcg for r in rows), start,
        total(r.notional_closing for r in rows), total(r.notional_movement for r in rows),
        total(r.reversal for r in rows), tuple(checks),
        "failed" if failed else "passed" if a.appraisal else "unchecked",
        os.path.join(a.out, f"q{a.quarter}_review.html"))
