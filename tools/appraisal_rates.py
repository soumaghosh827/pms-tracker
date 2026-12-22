"""Take quarter-end prices from an extracted portfolio appraisal and check holdings. Screen shows IDs, never names."""
import csv
import difflib
import os
import re
import sys
from collections import defaultdict

from compare_q2_gains import aliases, load_book, openpyxl, read, v2


def number(cell):
    """First number in a cell, or None. A cell may hold 'market value accrued income'."""
    if isinstance(cell, (int, float)):
        return float(cell)
    parts = str(cell or "").replace(",", "").split()
    try:
        return float(parts[0])
    except (IndexError, ValueError):
        return None


def appraisal_rows(path):
    wanted = dict(name=r"security", qty=r"quantity$", cost=r"cost$", price=r"(market)?price$", value=r"marketvalue")
    rows, found = [], False
    for ws in openpyxl.load_workbook(path, data_only=True):
        cols = None
        for no, row in enumerate(ws.iter_rows(values_only=True), start=1):
            if cols is None:
                heads = [v2.norm(c or "") for c in row]
                hit = {k: next((i for i, h in enumerate(heads) if re.match(p, h)), None) for k, p in wanted.items()}
                if None not in (hit["name"], hit["qty"], hit["price"]):
                    cols, found = hit, True
                continue
            r = {k: (row[i] if i is not None else None) for k, i in cols.items()}
            r = {k: v if k == "name" else number(v) for k, v in r.items()}
            r["where"] = f"{ws.title} row {no}"
            if r["qty"] is not None and r["price"] is not None:
                rows.append(r)
    if not found:
        sys.exit("STOPPED: no header row with Security, Quantity and Price found.")
    return rows


def main(workbook, appraisal, lots_path, day):
    load_book(workbook)  # same ID numbering as the other reports
    folder = os.path.dirname(os.path.abspath(lots_path))
    same = aliases(folder)

    def base(name):
        n = v2.norm(name)
        return same.get(n, n)

    qty, cost, names = defaultdict(float), defaultdict(float), {}
    for r in read(lots_path):
        s = base(r["security"])
        names.setdefault(s, r["security"])
        qty[s] += float(r["quantity"] or 0)
        cost[s] += float(r["quantity"] or 0) * float(r["cost_per_unit"] or 0)
    held = {s for s in qty if qty[s] > 0.001}

    a_qty, a_cost, price = defaultdict(float), defaultdict(float), {}
    unmatched, bad_value, clash = [], [], set()
    rows = appraisal_rows(appraisal)
    for r in rows:
        s = base(r["name"] or "")
        if r["value"] is not None and abs(r["qty"] * r["price"] - r["value"]) > max(1.0, abs(r["value"]) * 1e-4):
            bad_value.append(r["where"])
        if s not in held:
            best = max(held, key=lambda h: difflib.SequenceMatcher(None, s, h).ratio(), default=None)
            like = difflib.SequenceMatcher(None, s, best or "").ratio()
            named = {base(x["name"] or "") for x in rows}
            if best and best not in named and abs(r["qty"] - qty[best]) <= 0.001:
                print(f"{r['where']} -> {v2.sid(best)}: closest name ({like:.0%}) and same quantity")
                s = best
            else:
                unmatched.append(f"{r['where']}: qty {r['qty']:,.2f}, closest {v2.sid(best)} ({like:.0%})")
                continue
        if s in price and abs(price[s] - r["price"]) > 0.01:
            clash.add(v2.sid(s))
        price[s] = r["price"]
        a_qty[s] += r["qty"]
        a_cost[s] += r["cost"] or 0.0

    both = sorted(held & set(price), key=v2.sid)
    diff = [s for s in both if abs(a_qty[s] - qty[s]) > 0.001]
    print(f"Appraisal rows: {len(rows)} | app holds: {len(held)} | matched: {len(both)}")
    print(f"Quantity differences: {len(diff)}")
    for s in diff:
        print(f"  {v2.sid(s)}: appraisal {a_qty[s]:,.2f} | app {qty[s]:,.2f}")
    print(f"Held by app, no price: {', '.join(sorted(v2.sid(s) for s in held - set(price))) or 'none'}")
    print(f"Appraisal rows not matched: {len(unmatched)}")
    for line in unmatched:
        print(f"  {line}")
    print(f"Rows where qty x price is not market value: {', '.join(bad_value) or 'none'}")
    if clash:
        print(f"Two different prices for: {', '.join(sorted(clash))}")
    total_cost = sum(cost[s] for s in both)
    value = sum(qty[s] * price[s] for s in both)
    print(f"Matched only: cost app {total_cost:,.2f} | cost appraisal {sum(a_cost[s] for s in both):,.2f}")
    print(f"Matched only: value {value:,.2f} | notional gain (value - app cost) {value - total_cost:,.2f}")

    path = os.path.join(folder, f"rates_{day}.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["security", "rate_date", "rate"])
        w.writerows([names[s], day, price[s]] for s in both)
    print(f"Written: {path} ({len(both)} rates)")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit("usage: appraisal_rates.py workbook.xlsx appraisal.xlsx lots.csv YYYY-MM-DD")
    main(*sys.argv[1:])
