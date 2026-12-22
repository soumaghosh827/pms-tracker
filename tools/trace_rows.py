"""Show where the workbook records chosen IDs. Prints sheet rows, dates and quantities, never names."""
import difflib
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "legacy"))

import openpyxl  # noqa: E402
import pms_rules_probe_v2 as v2  # noqa: E402


def main(workbook, ids):
    wb = openpyxl.load_workbook(workbook, data_only=True)
    tx = v2.load_tx(wb, defaultdict(Counter))
    for e in tx:  # same ID order as the old engine
        v2.sid(e["sec"])
    sheets = v2.load_main(wb, defaultdict(Counter))
    for rows in sheets.values():
        for r in rows:
            v2.sid(r["sec"])
    names = {i: n for n, i in v2.SEC_IDS.items()}
    statement_names = {e["sec"] for e in tx}

    for wanted in ids:
        sec = names.get(wanted)
        if sec is None:
            print(f"\n{wanted}: not found")
            continue
        print(f"\n{wanted}")
        for fy in ("25-26", "26-27"):
            for r in sheets.get(fy, []):
                if r["sec"] != sec:
                    continue
                parts = [f"{label} {r.get(key + '_qty'):,.2f} ({r.get(key + '_date') or 'no date'})"
                         for key, label in (("open", "opening"), ("buy", "bought"), ("sale", "sold"))
                         if r.get(key + "_qty")]
                print(f"  {v2.MAIN_SHEETS[fy]} row {r['row']}: {', '.join(parts) or 'no quantity'}")
        totals = Counter()
        for e in tx:
            if e["sec"] == sec:
                totals[(e["fy"], v2.classify(e))] += abs(e["qty"])
        for (fy, side), qty in sorted(totals.items()):
            print(f"  statement {fy}: {side} {qty:,.2f}")
        if not totals:
            print("  in no transaction statement")
        others = statement_names - {sec}
        if others:
            best = max(others, key=lambda n: difflib.SequenceMatcher(None, sec, n).ratio())
            like = difflib.SequenceMatcher(None, sec, best).ratio()
            print(f"  closest other statement name: {v2.sid(best)} ({like:.0%} similar)")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit("usage: trace_rows.py workbook.xlsx S001 [S002 ...]")
    main(sys.argv[1], sys.argv[2:])
