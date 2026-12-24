"""Run one quarter from the previous quarter's closing lots, then check the result. Screen shows no names."""
import argparse
import datetime as dt
import os
import sys
from collections import defaultdict
from dataclasses import replace

from run_q2 import load_rates, money, total, write  # also puts the project and legacy folders on sys.path

import openpyxl
import pms_rules_probe_v2 as v2
from compare_q2_gains import read
from pmsgains.core.engine import run_quarters
from pmsgains.core.models import BUY, OTHER, SELL, Lot, Split, Txn
from pmsgains.core.quarters import fy_quarters
from pmsgains.core.rules import cost_net, proceeds_net
from pmsgains.ledger.mapper import load
from pmsgains.ledger.register import Register, key

AMOUNT_GAP = 0.01  # settlement amount may differ from quantity x price by brokerage and STT only


def load_actions(path, base):
    """CSV: security,type,date,value. Bonus value = shares received; split value = new shares per old."""
    bonus, splits = [], []
    for i, r in enumerate(read(path) if path else [], start=2):
        sec, day, value = base(r["security"]), v2.to_date(r["date"]), v2.num(r["value"])
        kind = r["type"].strip().lower()
        if day is None or not value or kind not in ("bonus", "split"):
            sys.exit(f"STOPPED: actions row {i} is not readable")
        if kind == "split":
            splits.append(Split(sec, day, value))
        else:
            bonus.append(Txn(sec, day, OTHER, value, 0.0, 0.0, 0.0, None, "Bonus", 100000 + i,
                             f"actions file row {i}"))
    return bonus, splits


def workbook_rows(path, q, base):
    """Corporate-action rows the statement does not carry (bonus shares)."""
    wb = openpyxl.load_workbook(path, data_only=True)
    return [Txn(base(e["secraw"]), e["date"], OTHER, abs(e["qty"]), e["price"], e["sa"], e["stt"] or 0.0,
                None, e["desc"], e["seq"], f"workbook statement sheet {e['fy']} row {e['seq']}")
            for e in v2.load_tx(wb, defaultdict(lambda: defaultdict(int)))
            if q.start < e["date"] <= q.end and v2.classify(e) == "other"]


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


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("opening")
    p.add_argument("statement", help="extractor output .xlsx")
    p.add_argument("out")
    p.add_argument("rates", nargs="+")
    p.add_argument("--fy", type=int, required=True, help="2026 means 2026-27")
    p.add_argument("--quarter", type=int, choices=(1, 2, 3, 4), required=True)
    p.add_argument("--aliases")
    p.add_argument("--register", help="security register; replaces --aliases")
    p.add_argument("--actions")
    p.add_argument("--workbook", help="take bonus rows from the workbook's statement sheets")
    p.add_argument("--basis", choices=("year", "quarter"), default="year")
    a = p.parse_args(argv)

    same = {v2.norm(r["alias"]): v2.norm(r["base"]) for r in read(a.aliases)} if a.aliases else {}
    names = {}

    register = Register.load(a.register) if a.register else None
    unknown = set()

    def group(name):
        if register is None:
            return same.get(v2.norm(name), v2.norm(name))
        return register.main_key(name) or key(name)

    def base(name):
        sec = group(name)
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
        lots.append(Lot(sec, v2.to_date(r["purchase_date"]), v2.num(r["quantity"]), v2.num(r["cost_per_unit"]),
                        source=r.get("source") or f"{os.path.basename(a.opening)} row {i}"))

    rates = {}
    for (sec, day), rate in load_rates(a.rates).items():
        at = (group(sec), day)
        if at in rates and abs(rates[at] - rate) > 0.01:
            sys.exit("STOPPED: two different rates for one security and date (check aliases)")
        rates[at] = rate

    trades, problems = load(a.statement)
    trades = [replace(t, security=base(t.security)) for t in trades]
    bonus, splits = load_actions(a.actions, base)
    if a.workbook:
        bonus += workbook_rows(a.workbook, q, base)
    txns = trades + [t for t in bonus if q.start < t.date <= q.end]
    if unknown:
        os.makedirs(a.out, exist_ok=True)
        write(os.path.join(a.out, "names_to_confirm.csv"),
              ["name", "same_as", "suggestion_1", "suggestion_2", "suggestion_3"],
              [[n, "", *(f"{i} {s}" for i, s in register.suggest(n))] for n in sorted(unknown)])
        sys.exit(f"STOPPED: {len(unknown)} names are not in the register. "
                 "Fill same_as in names_to_confirm.csv (an ID, or new), then run security_register.py confirm.")

    res = run_quarters([t for t in txns if t.security not in carried],
                       [l for l in lots if l.security not in carried], [q], rates,
                       splits=splits, reversal_basis=a.basis)
    held = set(res.held) | carried
    closing = [l for l in res.closing if l.security not in carried] + [l for l in lots if l.security in carried]
    rows = res.quarters

    outside = [t for t in trades if not q.start < t.date <= q.end]
    odd = [t for t in trades if t.quantity and t.price and t.settlement_amount is not None
           and abs(t.settlement_amount - t.quantity * t.price) > AMOUNT_GAP * t.quantity * t.price]
    inside = [t for t in txns if q.start < t.date <= q.end and t.security not in carried
              and t.quantity and t.settlement_amount is not None]
    inside = [replace(t, side=BUY, price=0.0, settlement_amount=0.0, stt=0.0)
              if t.side == OTHER and t.description.strip().lower() == "bonus" else t for t in inside]
    bad = balance([l for l in lots if l.security not in carried], [t for t in inside if t.side != OTHER],
                  [s for s in splits if q.start < s.date <= q.end], res, held)
    missing = [r.security for r in rows if None in (r.notional_closing, r.notional_movement, r.reversal)]
    new = {t.security for t in txns} - {l.security for l in lots}

    checks = [("statement rows that could not be read", len(problems)),
              ("trades dated outside the quarter", len(outside)),
              ("amounts far from quantity x price", len(odd)),
              ("securities held back", len(held)),
              ("securities that do not balance", len(bad)),
              ("securities missing a rate", len(missing))]

    os.makedirs(a.out, exist_ok=True)
    end = f"{q.end:%d%b%y}".lower()
    write(os.path.join(a.out, f"q{a.quarter}_summary.csv"),
          ["security", "ltcg", "stcg", "closing_quantity", "notional_closing", "notional_movement", "reversal"],
          [[names[r.security], r.ltcg, r.stcg, r.closing_quantity, r.notional_closing, r.notional_movement,
            r.reversal] for r in rows])
    write(os.path.join(a.out, f"closing_{end}.csv"),
          ["security", "purchase_date", "quantity", "cost_per_unit", "status", "source"],
          [[names[l.security], l.purchase_date, l.quantity, l.unit_cost, "HELD" if l.security in held else "ok",
            l.source] for l in closing])
    write(os.path.join(a.out, f"q{a.quarter}_trail.csv"),
          ["security", "sale_date", "quantity", "sale_rate", "sale_source", "purchase_date", "cost_per_unit",
           "buy_source", "gain", "term", "reversal"],
          [[names[x.security], x.sale_date, x.quantity, x.proceeds_per_unit, x.sale_source, x.purchase_date,
            x.cost_per_unit, x.buy_source, round(x.gain, 2), x.term,
            None if x.reversal is None else round(x.reversal, 2)] for x in res.realised])
    write(os.path.join(a.out, f"q{a.quarter}_checks.csv"), ["security", "issue", "row"],
          [[names[t.security], "dated outside the quarter", t.source_row] for t in outside]
          + [[names[t.security], "amount far from quantity x price", t.source_row] for t in odd]
          + [[names[s], "; ".join(sorted(res.held.get(s, {"held earlier"}))), ""] for s in sorted(held)]
          + [[names[s], why, ""] for s, why in sorted(bad.items())]
          + [[names[s], "rate missing", ""] for s in missing]
          + [[names[s], "new name, not in opening lots", ""] for s in sorted(new)])

    print(f"Quarter Q{a.quarter}: {q.start:%d %b %Y} to {q.end:%d %b %Y} | reversal basis: {a.basis}")
    print(f"Statement trades: {len(trades)} | bonus rows: {len(txns) - len(trades)} | new names: {len(new)}")
    print(f"Securities completed: {len(rows)} | lots at end: {len(closing)}")
    print(f"Trail lines: {len(res.realised)}")
    print(f"LTCG: {sum(r.ltcg for r in rows):,.2f} | STCG: {sum(r.stcg for r in rows):,.2f}")
    start = total(None if r.notional_movement is None else r.notional_closing - r.notional_movement for r in rows)
    print(f"Notional at start: {money(start)}")
    print(f"Notional at end: {money(total(r.notional_closing for r in rows))}")
    print(f"Movement: {money(total(r.notional_movement for r in rows))}")
    print(f"Reversal: {money(total(r.reversal for r in rows))}")
    print("Checks:")
    for label, n in checks:
        print(f"  {'ok  ' if not n else 'FAIL'} {label}: {n}")
    failed = any(n for _, n in checks)
    print("RESULT: NOT RELIABLE, see the checks file" if failed else "RESULT: all checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
