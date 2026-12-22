"""Show every workbook row for chosen IDs: numbers, dates and action words only, never names."""
import csv
import datetime as dt
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "legacy"))

import openpyxl  # noqa: E402
import pms_rules_probe_v2 as v2  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

WORDS = re.compile(r"buy\s*back|bonus|split|demerger|merger|rights|transfer|dividend|reinvest|buy|purchase|sell|sale", re.I)


def show(value):
    if value is None:
        return "blank"
    if isinstance(value, dt.date):
        return value.strftime("%d-%m-%Y")
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def main(workbook, map_path, ids):
    with open(map_path, newline="", encoding="utf-8-sig") as f:
        wanted = {v2.norm(row[1]): row[0] for row in csv.reader(f) if row and row[0] in ids}
    wb = openpyxl.load_workbook(workbook, data_only=True)

    print("MAIN SHEETS")
    for fy, rows in v2.load_main(wb, defaultdict(Counter)).items():
        for r in rows:
            if r["sec"] in wanted:
                cells = [f"{k}={show(v)}" for k, v in r.items()
                         if k not in ("fy", "row", "sec", "nodate") and (v is not None or k.startswith("open_"))]
                print(f"  {wanted[r['sec']]} | {v2.MAIN_SHEETS[fy]} row {r['row']}: {', '.join(cells)}")

    print("OTHER SHEETS (by column letter)")
    for ws in wb:
        if ws.title in v2.MAIN_SHEETS.values():
            continue
        for number, row in enumerate(ws.iter_rows(values_only=True), start=1):
            found = [wanted[v2.norm(v)] for v in row if isinstance(v, str) and v2.norm(v) in wanted]
            if not found:
                continue
            cells = []
            for i, v in enumerate(row, start=1):
                if isinstance(v, (int, float, dt.date)):
                    cells.append(f"{get_column_letter(i)}={show(v)}")
                elif isinstance(v, str) and v2.norm(v) not in wanted and WORDS.search(v):
                    cells.append(f"{get_column_letter(i)}={WORDS.search(v)[0]}")
            print(f"  {found[0]} | {ws.title} row {number}: {', '.join(cells)}")

    missing = set(ids) - set(wanted.values())
    if missing:
        print(f"Not in the ID map: {', '.join(sorted(missing))}")


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit("usage: show_rows.py workbook.xlsx security_id_map.csv S001 [S002 ...]")
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
