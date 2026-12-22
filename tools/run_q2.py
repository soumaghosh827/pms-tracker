"""July-September 2026: 30 June lots + extractor trades + workbook bonus rows. Screen output has no names."""
import csv
import os
import sys
from collections import Counter, defaultdict
from dataclasses import replace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "legacy"))

import openpyxl  # noqa: E402
from compare_q2_gains import load_book  # noqa: E402
import pms_rules_probe_v2 as v2  # noqa: E402
from pmsgains.core.engine import run_quarters  # noqa: E402
from pmsgains.core.models import OTHER, Lot, Txn  # noqa: E402
from pmsgains.core.quarters import fy_quarters  # noqa: E402
from pmsgains.ledger.mapper import load  # noqa: E402


def write(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def load_rates(paths):
    rates = {}
    for path in paths:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                rates[(v2.norm(r["security"]), v2.to_date(r["rate_date"]))] = v2.num(r["rate"])
    return rates


def total(values):
    """Sum, or None when any value is missing (a missing rate is never zero)."""
    values = list(values)
    return None if None in values else sum(values)


def money(value):
    return "not available" if value is None else f"{value:,.2f}"


def main(workbook, opening, extract, out, rate_files=(), basis="quarter"):
    names, lots, carried = {}, [], set()
    with open(opening, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            sec = v2.norm(r["security"])
            names.setdefault(sec, r["security"])
            if r["status"] != "ok":
                carried.add(sec)
            lots.append(Lot(sec, v2.to_date(r["purchase_date"]), v2.num(r["quantity"]), v2.num(r["cost_per_unit"])))

    q2 = fy_quarters(2026)[1]
    txns, problems = load(extract)
    for i, t in enumerate(txns):
        sec = v2.norm(t.security)
        names.setdefault(sec, t.security)
        txns[i] = replace(t, security=sec)
    trades = len(txns)

    wb = openpyxl.load_workbook(workbook, data_only=True)
    for e in v2.load_tx(wb, defaultdict(Counter)):
        if e["fy"] == "26-27" and q2.start < e["date"] <= q2.end and v2.classify(e) == "other":
            names.setdefault(e["sec"], e["secraw"])
            txns.append(Txn(e["sec"], e["date"], OTHER, abs(e["qty"]), e["price"], e["sa"], e["stt"] or 0.0,
                            None, e["desc"], e["seq"]))

    res = run_quarters([t for t in txns if t.security not in carried],
                       [l for l in lots if l.security not in carried], [q2], load_rates(rate_files), reversal_basis=basis)
    held = set(res.held) | carried
    closing = [l for l in res.closing if l.security not in carried] + [l for l in lots if l.security in carried]

    os.makedirs(out, exist_ok=True)
    write(os.path.join(out, "q2_summary.csv"), ["security", "ltcg", "stcg", "closing_quantity", "notional_closing", "notional_movement", "reversal"],
          [[names[r.security], r.ltcg, r.stcg, r.closing_quantity, r.notional_closing, r.notional_movement, r.reversal]
           for r in res.quarters])
    write(os.path.join(out, "closing_30sep26.csv"),
          ["security", "purchase_date", "quantity", "cost_per_unit", "status"],
          [[names[l.security], l.purchase_date, l.quantity, l.unit_cost, "HELD" if l.security in held else "ok"]
           for l in closing])
    write(os.path.join(out, "q2_held.csv"), ["security", "reason"],
          [[names[s], "; ".join(sorted(res.held.get(s, {"held earlier"})))] for s in sorted(held)])

    print(f"PDF trades: {trades} | other workbook rows: {len(txns) - trades} | mapper problems: {len(problems)}")
    print(f"Securities completed: {len(res.quarters)} | held: {len(held)} | lots at 30 Sep: {len(closing)}")
    print(f"LTCG: {sum(r.ltcg for r in res.quarters):,.2f} | STCG: {sum(r.stcg for r in res.quarters):,.2f}")
    if rate_files:
        rows = res.quarters
        start = total(None if r.notional_movement is None else r.notional_closing - r.notional_movement
                      for r in rows)
        print(f"Notional at 30 Jun: {money(start)}")
        print(f"Notional at 30 Sep: {money(total(r.notional_closing for r in rows))}")
        print(f"Movement in the quarter: {money(total(r.notional_movement for r in rows))}")
        print(f"Reversal on shares sold ({basis} basis): {money(total(r.reversal for r in rows))}")
        missing = [r.security for r in rows if None in (r.notional_movement, r.reversal)]
        if missing:
            load_book(workbook)  # same ID numbering as the other reports
            print(f"Missing a rate: {', '.join(sorted(v2.sid(s) for s in missing))}")
    for kind, n in Counter(f.kind for f in res.flags).most_common():
        print(f"  {n} x {kind}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--reversal-from-march"]
    if len(args) < 4:
        sys.exit("usage: run_q2.py workbook.xlsx opening.csv transactions.xlsx out_folder "
                 "[rates.csv ...] [--reversal-from-march]")
    main(*args[:4], rate_files=args[4:], basis="year" if len(args) < len(sys.argv) - 1 else "quarter")
