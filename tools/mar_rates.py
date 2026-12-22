"""Write 31 Mar rates (FV rate on unsold 25-26 rows) to out_folder/rates_2026-03-31.csv. Private: holds names."""
import csv
import os
import sys
from collections import defaultdict

from compare_q2_gains import aliases, load_book


def main(workbook, out):
    _, sheets, _ = load_book(workbook)
    same = aliases(out)

    found = defaultdict(set)
    for r in sheets.get("25-26", []):
        if not r.get("sale_qty") and r.get("fv_rate"):
            found[same.get(r["sec"], r["sec"])].add(round(r["fv_rate"], 2))

    clash = [sec for sec, rates in found.items() if len(rates) > 1]
    if clash:
        sys.exit(f"{len(clash)} securities have more than one 31 Mar rate; nothing written")

    rates = {sec: next(iter(values)) for sec, values in found.items()}
    for other, base in same.items():  # the app may hold either name
        if base in rates:
            rates[other] = rates[base]

    path = os.path.join(out, "rates_2026-03-31.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["security", "rate_date", "rate"])
        w.writerows([sec, "2026-03-31", rate] for sec, rate in sorted(rates.items()))
    print(f"Securities with a 31 Mar rate: {len(found)} | rows written: {len(rates)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: mar_rates.py workbook.xlsx out_folder")
    main(*sys.argv[1:])
