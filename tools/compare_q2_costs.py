"""Compare the cost of shares still held at 30 Sep with the workbook. Screen shows IDs, never names."""
import datetime as dt
import os
import sys
from collections import defaultdict

from compare_q2_gains import TOL_MONEY, aliases, load_book, read, v2
from pmsgains.core.quarters import fy_quarters


def held_qty(rows, end):
    qty = defaultdict(float)
    for r in rows:
        qty[r["sec"]] += r.get("open_qty") or 0.0
        if r.get("buy_qty") and (r.get("buy_date") is None or r["buy_date"] <= end):
            qty[r["sec"]] += r["buy_qty"]
        day = r.get("sale_date")
        if r.get("sale_qty") and day is not None and day <= end:
            qty[r["sec"]] -= r["sale_qty"]
    return qty


def show(row):
    def text(v):
        return f"{v:,.2f}" if isinstance(v, float) else str(v)
    keys = ("open_date", "open_qty", "open_cost", "buy_date", "buy_qty", "buy_amt",
            "sale_date", "sale_qty", "sell", "ltcg", "stcg")
    return f"    row {row['row']}: " + ", ".join(f"{k}={text(row[k])}" for k in keys if row.get(k) is not None)


def blanks(items, q2_start):
    """Group unreadable rows: which cells are blank, and when the sale happened."""
    groups = defaultdict(list)
    for row, what in items:
        day = row.get("sale_date")
        when = "" if what.startswith("opening") else (
            "sold before 1 Apr" if day < dt.date(2026, 4, 1) else
            "sold Apr-Jun" if day <= q2_start else "sold Jul-Sep")
        missing = [k for k in ("sell", "ltcg", "stcg") if row.get(k) is None] if when else []
        label = f"{what} {when}" + (f" (blank: {'/'.join(missing)})" if missing else "")
        groups[label.strip()].append(row["row"])
    return [f"{label}: {len(n)} rows, first {n[0]}, last {n[-1]}" for label, n in groups.items()]


def workbook_cost(rows, end):
    """Cost held = opening cost + buy amounts - cost of sold shares (sell - LTCG - STCG)."""
    cost, bad = defaultdict(float), defaultdict(list)
    for r in rows:
        sec = r["sec"]
        cost[sec] += 0.0
        if r.get("open_qty"):
            if r.get("open_cost") is None:
                bad[sec].append((r, "opening cost blank"))
            cost[sec] += r.get("open_cost") or 0.0
        if r.get("buy_qty") and (r.get("buy_date") is None or r["buy_date"] <= end):
            cost[sec] += r.get("buy_amt") or 0.0  # blank amount = bonus, zero cost
        day = r.get("sale_date")
        if r.get("sale_qty") and day is not None and day <= end:
            if r.get("sell") is None or (r.get("ltcg") is None and r.get("stcg") is None):
                bad[sec].append((r, "sale"))
            else:
                cost[sec] -= r["sell"] - (r.get("ltcg") or 0.0) - (r.get("stcg") or 0.0)
    return cost, bad


def main(workbook, out):
    _, sheets, _ = load_book(workbook)
    same = aliases(out)
    rows = sheets.get("26-27", [])
    for r in rows:
        r["sec"] = same.get(r["sec"], r["sec"])
    q2 = fy_quarters(2026)[1]
    book, bad = workbook_cost(rows, q2.end)
    qty = held_qty(rows, q2.end)

    app, app_qty = defaultdict(float), defaultdict(float)
    for r in read(os.path.join(out, "closing_30sep26.csv")):
        name = v2.norm(r["security"])
        app_qty[same.get(name, name)] += float(r["quantity"] or 0)
        app[same.get(name, name)] += float(r["quantity"] or 0) * float(r["cost_per_unit"] or 0)

    every = sorted(set(book) | set(app), key=v2.sid)
    keys = [s for s in every if abs(qty.get(s, 0.0)) > 0.001 or abs(app_qty.get(s, 0.0)) > 0.001]
    bad = {s: bad[s] for s in keys if s in bad}
    print(f"Fully sold, nothing held (skipped): {len(every) - len(keys)}")
    clean = [s for s in keys if s not in bad]
    diff = [s for s in clean if abs(app.get(s, 0.0) - book.get(s, 0.0)) > TOL_MONEY]
    print(f"Securities: {len(keys)} | compared: {len(clean)} | different: {len(diff)} | "
          f"not comparable: {len(bad)}")
    print(f"Cost held (compared only): workbook {sum(book.get(s, 0.0) for s in clean):,.2f} | "
          f"app {sum(app.get(s, 0.0) for s in clean):,.2f}")
    for s in diff:
        w, a = book.get(s, 0.0), app.get(s, 0.0)
        print(f"  {v2.sid(s)}: workbook {w:,.2f} | app {a:,.2f} | app minus workbook {a - w:+,.2f}")
        print(f"    quantity held: workbook {qty.get(s, 0.0):,.2f} | app {app_qty.get(s, 0.0):,.2f}")
        for row in [r for r in rows if r["sec"] == s][:40]:
            print(show(row))
    for s in sorted(bad, key=v2.sid):
        print(f"  {v2.sid(s)} not comparable, held {qty.get(s, 0.0):,.2f}:")
        for line in blanks(bad[s], q2.start):
            print(f"    {line}")
        for row in [r for r in rows if r["sec"] == s]:
            print(show(row))
        for r in read(os.path.join(out, "closing_30sep26.csv")):
            name = v2.norm(r["security"])
            if same.get(name, name) == s:
                print(f"    app lot: {r['purchase_date']} qty={float(r['quantity']):,.2f} "
                      f"cost/unit={float(r['cost_per_unit']):,.2f}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: compare_q2_costs.py workbook.xlsx out_folder")
    main(*sys.argv[1:])
