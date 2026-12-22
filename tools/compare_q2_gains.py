"""Compare July-September gains and 30 Sep quantities with the workbook. Screen shows IDs, never names."""
import csv
import difflib
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "legacy"))

import openpyxl  # noqa: E402
import pms_rules_probe_v2 as v2  # noqa: E402
from pmsgains.core.quarters import fy_quarters  # noqa: E402

TOL_MONEY = 1.0
TOL_QTY = 0.001


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def register(path):
    qty = defaultdict(float)
    if os.path.exists(path):
        for r in read(path):
            qty[v2.norm(r["security"])] += float(r["quantity"] or 0)
    return qty


def aliases(out):
    """other name -> base name, from out_folder/aliases.csv (private: it holds names)."""
    path = os.path.join(out, "aliases.csv")
    if not os.path.exists(path):
        return {}
    return {v2.norm(r["alias"]): v2.norm(r["base"]) for r in read(path)}


def load_book(workbook):
    """Workbook trades and Main Sheet rows, with IDs numbered as in earlier reports."""
    dq = defaultdict(Counter)
    wb = openpyxl.load_workbook(workbook, data_only=True)
    tx = v2.load_tx(wb, defaultdict(Counter))
    for e in tx:  # the old engine numbers statement names first, then Main Sheet names
        v2.sid(e["sec"])
    sheets = v2.load_main(wb, dq)
    for rows in sheets.values():
        for r in rows:
            v2.sid(r["sec"])
    return tx, sheets, dq


def trace(gap, main_rows, tx, out, q2, opening_path):
    """Where each quantity gap starts: 1 April, 30 June or inside the quarter."""
    parent = os.path.dirname(os.path.abspath(out))
    april = register(os.path.join(parent, "parity_25_26", "closing_register.csv"))
    june = register(opening_path)
    sept = register(os.path.join(out, "closing_30sep26.csv"))
    print("Trace (quantities):")
    for sec in gap:
        opening, moved = 0.0, Counter()
        for r in main_rows:
            if r["sec"] != sec:
                continue
            opening += r.get("open_qty") or 0.0
            for qty, day, side in ((r.get("buy_qty"), r.get("buy_date"), "buy"),
                                   (r.get("sale_qty"), r.get("sale_date"), "sell")):
                if not qty or (side == "sell" and day is None):
                    continue
                if day is None or day <= q2.start:
                    moved["q1 " + side] += qty
                elif day <= q2.end:
                    moved[side] += qty
        st = Counter()
        for e in tx:
            if e["sec"] == sec and e["fy"] == "26-27" and q2.start < e["date"] <= q2.end:
                st[v2.classify(e)] += abs(e["qty"])
        book_june = opening + moved["q1 buy"] - moved["q1 sell"]
        print(f"  {v2.sid(sec)}")
        print(f"    1 Apr : workbook {opening:,.2f} | app {april[sec]:,.2f}")
        print(f"    30 Jun: workbook {book_june:,.2f} | app {june[sec]:,.2f}")
        print(f"    30 Sep: workbook {book_june + moved['buy'] - moved['sell']:,.2f} | app {sept[sec]:,.2f}")
        print(f"    Jul-Sep Main Sheet: bought {moved['buy']:,.2f}, sold {moved['sell']:,.2f}")
        print(f"    Jul-Sep statement : bought {st['buy']:,.2f}, sold {st['sell']:,.2f}, other {st['other']:,.2f}")
    names = list(gap)
    for i, x in enumerate(names):
        for y in names[i + 1:]:
            if abs(gap[x] + gap[y]) <= TOL_QTY:
                like = difflib.SequenceMatcher(None, x, y).ratio()
                print(f"  {v2.sid(x)} and {v2.sid(y)} cancel out; names {like:.0%} similar")


def main(workbook, out, opening_path=None):
    opening_path = opening_path or os.path.join(out, "opening_30jun26.csv")
    q2 = fy_quarters(2026)[1]
    tx, sheets, dq = load_book(workbook)
    same = aliases(out)
    for row in tx + [r for rows in sheets.values() for r in rows]:
        row["sec"] = same.get(row["sec"], row["sec"])
    print(f"Aliases applied: {len(same)}")

    book = defaultdict(lambda: [0.0, 0.0, 0.0])  # LTCG, STCG, quantity at 30 Sep
    undated = 0
    for r in sheets.get("26-27", []):
        b = book[r["sec"]]
        b[2] += r.get("open_qty") or 0.0
        if r.get("buy_qty") and (r.get("buy_date") is None or r["buy_date"] <= q2.end):
            b[2] += r["buy_qty"]
        sold, day = r.get("sale_qty"), r.get("sale_date")
        if not sold:
            continue
        if day is None:
            undated += 1
            continue
        if day <= q2.end:
            b[2] -= sold
        if q2.start < day <= q2.end:
            b[0] += r.get("ltcg") or 0.0
            b[1] += r.get("stcg") or 0.0

    def base(name):
        return same.get(v2.norm(name), v2.norm(name))

    held = {base(r["security"]) for r in read(os.path.join(out, "q2_held.csv"))}
    app = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in read(os.path.join(out, "q2_summary.csv")):
        a = app[base(r["security"])]
        a[0] += float(r["ltcg"])
        a[1] += float(r["stcg"])
    for r in read(os.path.join(out, "closing_30sep26.csv")):
        app[base(r["security"])][2] += float(r["quantity"] or 0)

    keys = sorted((set(book) | set(app)) - held, key=v2.sid)
    totals = [[0.0] * 3, [0.0] * 3]
    lines, qty_gap = [], {}
    for sec in keys:
        w, a = book.get(sec, [0.0] * 3), app.get(sec, [0.0] * 3)
        for i in range(3):
            totals[0][i] += w[i]
            totals[1][i] += a[i]
        diff = [f"{label} {a[i] - w[i]:+,.2f}"
                for i, (label, tol) in enumerate((("LTCG", TOL_MONEY), ("STCG", TOL_MONEY), ("qty", TOL_QTY)))
                if abs(a[i] - w[i]) > tol]
        if abs(a[2] - w[2]) > TOL_QTY:
            qty_gap[sec] = a[2] - w[2]
        if diff:
            lines.append(f"  {v2.sid(sec)}: " + " | ".join(diff))

    print(f"Compared: {len(keys)} securities | held, left out: {len(held)} | different: {len(lines)}")
    for i, label in enumerate(("LTCG", "STCG", "qty")):
        print(f"{label}: workbook {totals[0][i]:,.2f} | app {totals[1][i]:,.2f}")
    print("Differences (app minus workbook):" if lines else "No differences.")
    print("\n".join(lines))
    if qty_gap:
        trace(qty_gap, sheets.get("26-27", []), tx, out, q2, opening_path)
    if undated:
        print(f"Workbook sale rows with no date (not counted): {undated}")
    for k, n in dq["26-27"].items():
        if "MISMATCH" in k or "unparsable" in k:
            print(f"Warning from workbook reader: {n} x {k}")

    exceptions = os.path.join(os.path.dirname(os.path.abspath(out)), "parity_25_26", "exceptions.csv")
    if os.path.exists(exceptions):
        print("Why held (from the FY25-26 run):")
        ids = {v2.sid(s) for s in held}
        for r in read(exceptions):
            if r["holds_security"] and v2.norm(r["security"]) in held:
                print(f"  {r['id']} {r['date']} {r['kind']}")
        print(f"  IDs in this run: {', '.join(sorted(ids))}")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit("usage: compare_q2_gains.py workbook.xlsx out_folder [opening.csv]")
    main(*sys.argv[1:])
