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


def main(workbook, opening, extract, out):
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
                       [l for l in lots if l.security not in carried], [q2], {})
    held = set(res.held) | carried
    closing = [l for l in res.closing if l.security not in carried] + [l for l in lots if l.security in carried]

    os.makedirs(out, exist_ok=True)
    write(os.path.join(out, "q2_summary.csv"), ["security", "ltcg", "stcg", "closing_quantity"],
          [[names[r.security], r.ltcg, r.stcg, r.closing_quantity] for r in res.quarters])
    write(os.path.join(out, "closing_30sep26.csv"),
          ["security", "purchase_date", "quantity", "cost_per_unit", "status"],
          [[names[l.security], l.purchase_date, l.quantity, l.unit_cost, "HELD" if l.security in held else "ok"]
           for l in closing])
    write(os.path.join(out, "q2_held.csv"), ["security", "reason"],
          [[names[s], "; ".join(sorted(res.held.get(s, {"held earlier"})))] for s in sorted(held)])

    print(f"PDF trades: {trades} | other workbook rows: {len(txns) - trades} | mapper problems: {len(problems)}")
    print(f"Securities completed: {len(res.quarters)} | held: {len(held)} | lots at 30 Sep: {len(closing)}")
    print(f"LTCG: {sum(r.ltcg for r in res.quarters):,.2f} | STCG: {sum(r.stcg for r in res.quarters):,.2f}")
    for kind, n in Counter(f.kind for f in res.flags).most_common():
        print(f"  {n} x {kind}")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit("usage: run_q2.py workbook.xlsx opening.csv transactions.xlsx out_folder")
    main(*sys.argv[1:])
