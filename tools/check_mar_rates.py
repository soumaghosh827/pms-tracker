"""Does the workbook's Jul-Sep reversal use 31 Mar rates? Screen shows IDs and counts, never names."""
import sys
from collections import Counter, defaultdict

import openpyxl

from compare_q2_gains import aliases, load_book, v2
from inspect_ng import unit_cost
from show_reversal import pattern
from pmsgains.core.quarters import fy_quarters

TOL = 0.05


def main(workbook, out):
    _, sheets, _ = load_book(workbook)
    same = aliases(out)
    q2 = fy_quarters(2026)[1]

    mar = defaultdict(set)  # FV rates on unsold rows of 25-26
    for r in sheets.get("25-26", []):
        if not r.get("sale_qty") and r.get("fv_rate"):
            mar[same.get(r["sec"], r["sec"])].add(round(r["fv_rate"], 2))

    ws = openpyxl.load_workbook(workbook)[v2.MAIN_SHEETS["26-27"]]  # formulas
    kinds, others = Counter(), []
    part, excess = [], 0.0
    for r in sheets.get("26-27", []):
        day = r.get("sale_date")
        if not r.get("sale_qty") or not day or not q2.start < day <= q2.end:
            continue
        sec = same.get(r["sec"], r["sec"])
        cost, per_unit = unit_cost(r), r.get("ng_unit")
        if per_unit is None or cost is None:
            kinds["NG/Unit or cost blank"] += 1
            print(f"  blank row {r['row']}: opening qty {r.get('open_qty')}, buy date {r.get('buy_date')}")
        elif sec not in mar:
            kinds["no 31 Mar rate"] += 1
        elif any(abs(cost + per_unit - rate) <= TOL for rate in mar[sec]):
            kinds["31 Mar rate"] += 1
        else:
            kinds["different"] += 1
            others.append(f"row {r['row']} {v2.sid(sec)}: implied {cost + per_unit:,.2f}, "
                          f"31 Mar {sorted(mar[sec])}")
        held = r.get("open_qty")
        if (pattern(ws[f"Q{r['row']}"].value, r["row"]) == "=P{r}*C{r}" and per_unit is not None
                and held is not None and abs(held - r["sale_qty"]) > 0.001):
            part.append(r["row"])
            excess += per_unit * (held - r["sale_qty"])

    print(f"Securities with a 31 Mar rate: {len(mar)} | with more than one: "
          f"{sum(len(v) > 1 for v in mar.values())}")
    print(f"Jul-Sep sale rows, implied rate is: {dict(kinds)}")
    for line in others[:8]:
        print(f"  {line}")
    print(f"Rows where reversal uses opening qty but less or more was sold: {len(part)} "
          f"(extra reversal {excess:,.2f}), rows {part[:10]}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: check_mar_rates.py workbook.xlsx out_folder")
    main(*sys.argv[1:])
