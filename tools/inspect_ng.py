"""Summarise the value, notional and reversal columns of Main Sheet 26-27. Screen shows totals, never names."""
import sys
from collections import Counter, defaultdict

import openpyxl

from compare_q2_gains import TOL_MONEY, aliases, load_book, read, v2
from pmsgains.core.quarters import fy_quarters

TOL_RATE = 0.01


def rate_map(path, same):
    rates = {}
    for r in read(path):
        name = v2.norm(r["security"])
        rates[same.get(name, name)] = v2.num(r["rate"])
    return rates


def period(day, q2):
    if day is None:
        return "no sale date"
    if day <= q2.start:
        return "sold by 30 Jun"
    return "sold Jul-Sep" if day <= q2.end else "sold after 30 Sep"


def rate_match(sec, value, june, sept):
    if sec not in june and sec not in sept:
        return "no app rate"
    j = sec in june and abs(june[sec] - value) <= TOL_RATE
    s = sec in sept and abs(sept[sec] - value) <= TOL_RATE
    if j and s:
        return "both"
    return "30 Jun" if j else "30 Sep" if s else "neither"


def headers(workbook):
    ws = openpyxl.load_workbook(workbook, data_only=True)[v2.MAIN_SHEETS["26-27"]]
    row = v2.find_header(ws, "security") or 1
    return {c: ws[f"{c}{row}"].value for c in "MNOPQ"}


def unit_cost(r):
    for qty, amount in (("open_qty", "open_cost"), ("buy_qty", "buy_amt")):
        if r.get(qty) and r.get(amount) is not None:
            return r[amount] / r[qty]
    return None


def reversal_kind(r, sec, june, sept, q2):
    """What the reversal on one Jul-Sep sale row agrees with."""
    value, cost = r.get("ng_rev"), unit_cost(r)
    if value is None:
        return "blank"
    if abs(value) <= TOL_MONEY:
        return "zero, bought Jul-Sep" if r.get("buy_date") and r["buy_date"] > q2.start else "zero, older lot"
    if cost is None:
        return "no cost on row"
    for label, rates in (("30 Jun", june), ("30 Sep", sept)):
        if sec in rates and abs(value - r["sale_qty"] * (rates[sec] - cost)) <= TOL_MONEY:
            return f"qty x ({label} rate - cost)"
    return "other"


def main(workbook, out, june_path, sept_path):
    _, sheets, _ = load_book(workbook)
    same = aliases(out)
    june, sept = rate_map(june_path, same), rate_map(sept_path, same)
    q2 = fy_quarters(2026)[1]
    rows = sheets.get("26-27", [])

    count, total = Counter(), defaultdict(float)
    matches = defaultdict(Counter)
    for r in rows:
        sec = same.get(r["sec"], r["sec"])
        kind = period(r.get("sale_date"), q2) if r.get("sale_qty") else "not sold"
        for key in ("fv", "ng", "ng_unit", "ng_rev"):
            if r.get(key) is not None:
                count[key, kind] += 1
                total[key, kind] += r[key]
        if r.get("fv_rate") is not None:
            matches[kind][rate_match(sec, r["fv_rate"], june, sept)] += 1

    kinds = Counter()
    for r in rows:
        if r.get("sale_qty") and period(r.get("sale_date"), q2) == "sold Jul-Sep":
            sec = same.get(r["sec"], r["sec"])
            kinds[reversal_kind(r, sec, june, sept, q2)] += 1

    print(f"Headers M-Q: {headers(workbook)}")
    print(f"Main Sheet 26-27 rows: {len(rows)}")
    for key, label in (("fv", "FV column"), ("ng", "NG column"), ("ng_unit", "NG/Unit column"),
                       ("ng_rev", "Reversal column")):
        print(f"{label}:")
        for kind in sorted(k for c, k in count if c == key):
            print(f"  {kind}: {count[key, kind]} rows, total {total[key, kind]:,.2f}")
        print(f"  all rows: {sum(v for (c, _), v in total.items() if c == key):,.2f}")
    print("FV rate column matches the app rate of:")
    for kind in sorted(matches):
        print(f"  {kind}: {dict(matches[kind])}")
    print(f"Jul-Sep sale rows, reversal agrees with: {dict(kinds)}")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit("usage: inspect_ng.py workbook.xlsx out_folder rates_jun.csv rates_sep.csv")
    main(*sys.argv[1:])
