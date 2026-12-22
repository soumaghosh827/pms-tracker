"""In 2025-26, which rate did reversal use in each quarter? Screen shows counts only."""
import datetime as dt
import sys
from collections import Counter, defaultdict

from compare_q2_gains import aliases, load_book
from inspect_ng import unit_cost
from pmsgains.core.quarters import fy_quarters

TOL = 0.05


def main(workbook, out):
    _, sheets, _ = load_book(workbook)
    same = aliases(out)

    mar = defaultdict(set)  # 31 Mar 2025 rates: FV rate on unsold 24-25 rows
    for r in sheets.get("24-25", []):
        if not r.get("sale_qty") and r.get("fv_rate"):
            mar[same.get(r["sec"], r["sec"])].add(round(r["fv_rate"], 2))
    print(f"Securities with a 31 Mar 2025 rate: {len(mar)}")

    for q in fy_quarters(2025):
        rate, new_lots = Counter(), Counter()
        for r in sheets.get("25-26", []):
            day = r.get("sale_date")
            if not r.get("sale_qty") or not day or not q.start < day <= q.end:
                continue
            sec = same.get(r["sec"], r["sec"])
            bought = r.get("buy_date")
            if bought and bought > dt.date(2025, 3, 31):  # no 31 Mar 2025 value exists for these
                filled = abs(r.get("ng_rev") or 0.0) > 0.005
                earlier = bought <= q.start
                new_lots[f"{'earlier' if earlier else 'same'} quarter, {'reversed' if filled else 'blank'}"] += 1
                continue
            cost, per_unit = unit_cost(r), r.get("ng_unit")
            if per_unit is None or cost is None:
                rate["blank"] += 1
            elif sec not in mar:
                rate["no rate"] += 1
            elif any(abs(cost + per_unit - v) <= TOL for v in mar[sec]):
                rate["31 Mar 2025 rate"] += 1
            else:
                rate["different rate"] += 1
        print(f"{q.label}: older lots {dict(rate)}")
        print(f"    lots bought in 2025-26 {dict(new_lots)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: check_fy25.py workbook.xlsx out_folder")
    main(*sys.argv[1:])
