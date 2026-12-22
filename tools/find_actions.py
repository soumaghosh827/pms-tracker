"""List split and other corporate-action rows in every sheet. Prints no security names."""
import datetime as dt
import re
import sys

import openpyxl

WORDS = re.compile(r"split|sub[- ]?division|bonus|merger|consolidat|face value|security (in|out)", re.I)


def main(path):
    found = 0
    for ws in openpyxl.load_workbook(path, data_only=True, read_only=True):
        for row_no, row in enumerate(ws.iter_rows(values_only=True), start=1):
            hits = [str(v).strip() for v in row if isinstance(v, str) and WORDS.search(v)]
            if not hits:
                continue
            values = [str(v.date()) if isinstance(v, dt.datetime) else f"{v:g}"
                      for v in row if isinstance(v, (int, float, dt.datetime))]
            print(f"{ws.title} | row {row_no} | {WORDS.search(hits[0]).group()} | {values[:8]}")
            found += 1
    print("Rows found:", found)


if __name__ == "__main__":
    main(sys.argv[1])
