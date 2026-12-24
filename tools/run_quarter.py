"""Run one quarter from the previous quarter's closing lots, then check the result. Screen shows no names."""
import argparse
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "legacy"))

import openpyxl  # noqa: E402
import pms_rules_probe_v2 as v2  # noqa: E402
from pmsgains.core.models import OTHER, Txn  # noqa: E402
from pmsgains.service.quarter import QuarterRequest, Stopped, money, run_quarter  # noqa: E402


def workbook_rows(path, q, base):
    """Corporate-action rows the statement does not carry (bonus shares)."""
    wb = openpyxl.load_workbook(path, data_only=True)
    return [Txn(base(e["secraw"]), e["date"], OTHER, abs(e["qty"]), e["price"], e["sa"], e["stt"] or 0.0,
                None, e["desc"], e["seq"], f"workbook statement sheet {e['fy']} row {e['seq']}")
            for e in v2.load_tx(wb, defaultdict(lambda: defaultdict(int)))
            if q.start < e["date"] <= q.end and v2.classify(e) == "other"]


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("opening")
    p.add_argument("statement", help="extractor output .xlsx")
    p.add_argument("out")
    p.add_argument("rates", nargs="+")
    p.add_argument("--fy", type=int, required=True, help="2026 means 2026-27")
    p.add_argument("--quarter", type=int, choices=(1, 2, 3, 4), required=True)
    p.add_argument("--aliases")
    p.add_argument("--register", help="security register; replaces --aliases")
    p.add_argument("--actions")
    p.add_argument("--workbook", help="take bonus rows from the workbook's statement sheets")
    p.add_argument("--basis", choices=("year", "quarter"), default="year")
    p.add_argument("--appraisal", help="extracted quarter-end appraisal .xlsx")
    p.add_argument("--choices", help="CSV security,rate: your chosen quarter-end rate where sources differ")
    a = p.parse_args(argv)

    extra = (lambda q, base: workbook_rows(a.workbook, q, base)) if a.workbook else None
    try:
        r = run_quarter(QuarterRequest(a.opening, a.statement, a.out, a.fy, a.quarter, tuple(a.rates), a.register,
                                       a.aliases, a.actions, a.basis, a.appraisal, a.choices, extra))
    except Stopped as e:
        sys.exit(str(e))

    print(f"Quarter Q{a.quarter}: {r.start:%d %b %Y} to {r.end:%d %b %Y} | reversal basis: {a.basis}")
    print(f"Statement trades: {r.trades} | bonus rows: {r.bonus_rows} | new names: {r.new_names}")
    print(f"Securities completed: {r.completed} | lots at end: {r.lots}")
    print(f"Trail lines: {r.trail_lines}")
    print(f"LTCG: {r.ltcg:,.2f} | STCG: {r.stcg:,.2f}")
    print(f"Notional at start: {money(r.notional_start)}")
    print(f"Notional at end: {money(r.notional_end)}")
    print(f"Movement: {money(r.movement)}")
    print(f"Reversal: {money(r.reversal)}")
    print("Checks:")
    for label, n in r.checks:
        print(f"  {'ok  ' if not n else 'FAIL'} {label}: {n}")
    print(f"Review page: q{a.quarter}_review.html")
    if r.status == "failed":
        print("RESULT: NOT RELIABLE, see the review page")
        return 1
    print("RESULT: all checks passed" if r.status == "passed" else "RESULT: NOT CHECKED against an appraisal")
    return 0 if r.status == "passed" else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
