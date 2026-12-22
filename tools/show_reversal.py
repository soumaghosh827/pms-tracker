"""How the workbook works out Jul-Sep reversal: formula patterns and sample rows. Screen shows IDs, never names."""
import re
import sys
from collections import Counter

import openpyxl

from compare_q2_gains import aliases, load_book, v2
from inspect_ng import rate_map, unit_cost
from pmsgains.core.quarters import fy_quarters


def pattern(value, row):
    """A cell's formula with its own row written as {r}, so copies of one formula group together."""
    if value is None:
        return "blank"
    if not (isinstance(value, str) and value.startswith("=")):
        return "typed number"
    value = re.sub(r'"[^"]*"', '"..."', value)
    return re.sub(rf"(?<=[A-Z])\$?{row}(?!\d)", "{r}", value)


def text(value):
    return "-" if value is None else f"{value:,.2f}"


def main(workbook, out, june_path, sept_path, samples="6"):
    _, sheets, _ = load_book(workbook)
    same = aliases(out)
    june, sept = rate_map(june_path, same), rate_map(sept_path, same)
    q2 = fy_quarters(2026)[1]
    ws = openpyxl.load_workbook(workbook)[v2.MAIN_SHEETS["26-27"]]  # formulas, not values
    sales = [r for r in sheets.get("26-27", [])
             if r.get("sale_qty") and r.get("sale_date") and q2.start < r["sale_date"] <= q2.end]

    for col, label in (("P", "NG/Unit"), ("Q", "Reversal")):
        found = Counter(pattern(ws[f"{col}{r['row']}"].value, r["row"]) for r in sales)
        print(f"{label} formulas on {len(sales)} Jul-Sep sale rows:")
        for formula, n in found.most_common(6):
            print(f"  {n} x {formula}")

    print("Sample rows (implied rate = unit cost + reversal / sale qty):")
    seen = set()
    for r in sales:
        sec = same.get(r["sec"], r["sec"])
        cost, rev = unit_cost(r), r.get("ng_rev")
        if sec in seen or rev is None:
            continue
        seen.add(sec)
        implied = None if cost is None else cost + rev / r["sale_qty"]
        print(f"  row {r['row']} {v2.sid(sec)}: sale qty {text(r['sale_qty'])}, unit cost {text(cost)}, "
              f"NG/Unit {text(r.get('ng_unit'))}, reversal {text(rev)}, implied rate {text(implied)}, "
              f"30 Jun rate {text(june.get(sec))}, 30 Sep rate {text(sept.get(sec))}")
        if len(seen) >= int(samples):
            break


if __name__ == "__main__":
    if len(sys.argv) not in (5, 6):
        sys.exit("usage: show_reversal.py workbook.xlsx out_folder rates_jun.csv rates_sep.csv [samples]")
    main(*sys.argv[1:])
