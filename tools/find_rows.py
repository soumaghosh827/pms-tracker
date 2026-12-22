"""Print sheet and row numbers for opening-cost differences. Prints no security names."""
import csv
import datetime as dt
import re
import sys

import openpyxl


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def main(workbook, exceptions, ids):
    wanted = {}
    with open(exceptions, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["id"] in ids and r["kind"].startswith("opening cost"):
                wanted[(norm(r["security"]), r["date"][:10])] = (r["id"], r["detail"])
    hits = {k: [] for k in wanted}
    for ws in openpyxl.load_workbook(workbook, data_only=True, read_only=True):
        for row_no, row in enumerate(ws.iter_rows(values_only=True), start=1):
            names = {norm(v) for v in row if isinstance(v, str)}
            dates = {str(v.date()) for v in row if isinstance(v, dt.datetime)}
            for sec, day in wanted:
                if sec in names and day in dates:
                    hits[(sec, day)].append(f"{ws.title}: row {row_no}")
    for key, (sid, detail) in wanted.items():
        print(f"\n{sid} | bought {key[1]} | {detail}")
        print("  " + "\n  ".join(hits[key] or ["no row found"]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], set(sys.argv[3:]) or {"S042", "S004"})
