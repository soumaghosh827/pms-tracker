"""List the bracket notes on Main Sheet names. The file is private; the screen shows counts only."""
import sys
from collections import Counter, defaultdict

from compare_q2_gains import openpyxl, v2  # also puts the project and legacy folders on sys.path
from run_q2 import write


def main(workbook, out):
    wb = openpyxl.load_workbook(workbook, data_only=True)
    found = {(r["fy"], r["name"], r["note"])
             for rows in v2.load_main(wb, defaultdict(Counter)).values() for r in rows}
    notes = sorted(x for x in found if x[2] or "(" in x[1])
    write(out, ["year", "security", "note"], notes)
    print(f"Notes: {sum(bool(x[2]) for x in found)} | names still containing a bracket: {sum('(' in x[1] for x in found)}")
    print(f"Written: {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: main_notes.py workbook.xlsx out.csv")
    main(*sys.argv[1:])
