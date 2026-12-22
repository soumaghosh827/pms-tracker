"""Compare July-September trades: extractor output vs workbook. Prints no security names."""
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "legacy"))

import openpyxl  # noqa: E402
import pms_rules_probe_v2 as v2  # noqa: E402
from pmsgains.core.quarters import fy_quarters  # noqa: E402
from pmsgains.ledger.mapper import load  # noqa: E402


def key(day, side, qty, price):
    return str(day), side, round(abs(qty or 0), 4), round(price or 0, 2)


def main(workbook, extract):
    q2 = fy_quarters(2026)[1]
    wb = openpyxl.load_workbook(workbook, data_only=True)
    book = Counter(key(e["date"], v2.classify(e), e["qty"], e["price"])
                   for e in v2.load_tx(wb, defaultdict(Counter))
                   if e["fy"] == "26-27" and q2.start < e["date"] <= q2.end)
    pdf = Counter(key(t.date, t.side, t.quantity, t.price) for t in load(extract)[0])

    print(f"Workbook: {sum(book.values())} | PDF: {sum(pdf.values())}")
    for label, diff in (("Only in workbook", book - pdf), ("Only in PDF", pdf - book)):
        print(f"{label}: {sum(diff.values())}")
        for (day, side, qty, price), n in sorted(diff.items()):
            print(f"  {day} {side} qty={qty:g} price={price} x{n} "
                  f"(rows like this: workbook {book[(day, side, qty, price)]}, PDF {pdf[(day, side, qty, price)]})")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: compare_q2.py workbook.xlsx transactions.xlsx")
    main(*sys.argv[1:])
