"""Run the old engine and the new core on the same inputs. Local only; reads your real workbook."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "legacy"))

import pms_fifo_engine as old  # noqa: E402
from pmsgains.core.fifo import run_fifo  # noqa: E402
from pmsgains.core.models import Lot, QuarterSpec, Txn  # noqa: E402

TOL = 0.01
FIELDS = ("ltcg", "stcg", "closing_quantity", "notional_closing", "notional_movement", "reversal")
OUT = {"path": "."}


def num(x):
    return None if x in ("", None) else float(x)


def compare_runs(events, lots, ends, rates):
    pre = frozenset(old.HELD)  # held by the old checks before matching starts
    res_old = old_run(events, lots, ends, rates)
    txns = [Txn(e["sec"], e["date"], e["side"], abs(e["qty"]), e["price"], e["sa"], e["stt"] or 0.0, None,
                e["desc"], e["seq"]) for e in events]
    opening = [Lot(l["sec"], l["date"], l["qty"], l["unit"]) for l in lots]
    quarters = [QuarterSpec(f"Q{i}", ends[i - 1], ends[i], ends[i - 1], ends[i]) for i in range(1, len(ends))]
    new = run_fifo(txns, opening, quarters, rates, pre_held=pre)
    old_rows = {(q["sec"], q["quarter"]): q for q in res_old[1]}
    new_rows = {(q.security, q.quarter): q for q in new.quarters}
    lines = [f"Old rows {len(old_rows)}, new rows {len(new_rows)}"]
    bad = 0
    for key in sorted(set(old_rows) | set(new_rows)):
        o, n = old_rows.get(key), new_rows.get(key)
        if o is None or n is None:
            bad += 1
            lines.append(f"  {old.v2.sid(key[0])} {key[1]}: present in {'old' if o else 'new'} only")
            continue
        for f in FIELDS:
            a, b = num(o[f]), getattr(n, f)
            if (a is None) != (b is None) or (a is not None and abs(a - b) > TOL):
                bad += 1
                lines.append(f"  {old.v2.sid(key[0])} {key[1]} {f} differs")
    held_old, held_new = set(old.HELD), set(new.held)
    if held_old != held_new:
        bad += 1
        lines.append("  held securities differ: " + ", ".join(sorted(old.v2.sid(s) for s in held_old ^ held_new)))
    lines.insert(0, "PARITY OK: 0 differences" if bad == 0 else f"PARITY FAILED: {bad} differences")
    text = "\n".join(lines)
    print(text)
    with open(os.path.join(OUT["path"], "parity_report.txt"), "w", encoding="utf-8") as fh:
        fh.write(text)
    return res_old


old_run = old.run
old.run = compare_runs
if "--out" in sys.argv:
    OUT["path"] = sys.argv[sys.argv.index("--out") + 1]
old.main()
