"""Roll FY25-26 closing lots forward to 30 June 2026 using the workbook's trades."""
import csv
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "legacy"))

import openpyxl  # noqa: E402
import pms_rules_probe_v2 as v2  # noqa: E402
from pmsgains.core.engine import run_quarters  # noqa: E402
from pmsgains.core.models import BUY, OTHER, SELL, Lot, Txn  # noqa: E402
from pmsgains.core.quarters import fy_quarters  # noqa: E402

SIDES = {"buy": BUY, "sell": SELL}


def main(workbook, register, out_path):
    names, lots, carried = {}, [], set()
    with open(register, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            sec = v2.norm(r["security"])
            names.setdefault(sec, r["security"])
            if r["status"] == "ok" and not r["quantity"]:
                continue  # fully sold: no lot left
            if r["status"] != "ok":
                carried.add(sec)
            lots.append(Lot(sec, v2.to_date(r["purchase_date"]), v2.num(r["quantity"]),
                            v2.num(r["cost_per_unit"]), source=r.get("source") or ""))

    wb = openpyxl.load_workbook(workbook, data_only=True)
    dq = defaultdict(Counter)
    q1 = fy_quarters(2026)[0]
    txns = []
    for e in v2.load_tx(wb, dq):
        if e["fy"] != "26-27" or not q1.start < e["date"] <= q1.end:
            continue
        names.setdefault(e["sec"], e["secraw"])
        txns.append(Txn(e["sec"], e["date"], SIDES.get(v2.classify(e), OTHER), abs(e["qty"]), e["price"],
                        e["sa"], e["stt"] or 0.0, None, e["desc"], e["seq"],
                        source=f"{v2.TX_SHEETS[e['fy']]} row {e['seq']}"))

    res = run_quarters([t for t in txns if t.security not in carried],
                       [l for l in lots if l.security not in carried], [q1], {})
    held = set(res.held) | carried
    closing = [l for l in res.closing if l.security not in carried]
    closing += [l for l in lots if l.security in carried]

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["security", "purchase_date", "quantity", "cost_per_unit", "status", "source"])
        for l in sorted(closing, key=lambda l: (names[l.security], str(l.purchase_date))):
            w.writerow([names[l.security], l.purchase_date, l.quantity, l.unit_cost,
                        "HELD" if l.security in held else "ok", l.source])

    print(f"Trades April-June: {len(txns)} | lots at 30 June: {len(closing)} | held securities: {len(held)}")
    for kind, n in Counter(f.kind for f in res.flags).most_common():
        print(f"  {n} x {kind}")
    skipped = {k: n for k, n in dq["26-27"].items() if k.startswith("skipped")}
    print("Rows skipped by the reader (all 26-27):", skipped or "none")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: roll_forward.py workbook.xlsx closing_register.csv out.csv")
    main(*sys.argv[1:])