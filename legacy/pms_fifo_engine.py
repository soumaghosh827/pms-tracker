#!/usr/bin/env python3
"""
PMS FIFO gains engine. Needs pms_rules_probe_v2.py and pms_rules_probe_v3.py in the SAME folder.

First year (opening lots taken from the Main Sheet):
    python pms_fifo_engine.py "workbook.xlsx" --fy 25-26 --out ./run_25_26 --compare
Next year (opening lots rolled forward from the previous run):
    python pms_fifo_engine.py "workbook.xlsx" --fy 26-27 --out ./run_26_27 --opening ./run_25_26/closing_register.csv
Options:
    --rates rates.csv        columns quarter_end,security,rate (fill in rates_needed.csv from a first run)
    --aliases aliases.csv    columns variant,canonical
    --opening-cost statement use the statement purchase cost where it differs (default: recorded)
    --keep-duplicates        keep exact-duplicate statement rows (default: exclude and flag)

PRIVATE: every .csv written here holds real names and amounts. Only run_summary.txt
(counts and anonymised IDs) is meant for sharing; read it before you do.
"""
import argparse
import csv
import datetime as dt
import difflib
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import openpyxl
from openpyxl.utils import column_index_from_string as CI
import pms_rules_probe_v2 as v2
import pms_rules_probe_v3 as v3

NAMES, HELD, EXC = {}, defaultdict(set), []


def flag(kind, sec, date="", detail="", hold=False):
    EXC.append(dict(security=NAMES.get(sec, sec), id=v2.sid(sec), date=date or "", kind=kind,
                    detail=detail, holds_security="YES" if hold else ""))
    if hold:
        HELD[sec].add(kind)


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def near(a, b):
    return v2.close(a, b, atol=1.0, rtol=0.005)


def check_raw_rows(wb, fy, canon):
    """Statement rows the probe loader would skip or silently zero. Any of them holds the security."""
    ws = wb[v2.TX_SHEETS[fy]]
    ci = {k: CI(c) - 1 for k, c in v2.TX_COLS.items()}
    hr = v2.find_header(ws, "transaction description") or 1
    for rno, row in enumerate(ws.iter_rows(min_row=hr + 1, values_only=True), start=hr + 1):
        g = lambda k: row[ci[k]] if ci[k] < len(row) else None
        name = g("sec")
        if not isinstance(name, str) or not name.strip():
            continue
        s, d = canon(v2.norm(name)), v2.to_date(g("date"))
        bad = []
        if d is None:
            bad.append("date unreadable")
        elif not dt.date(2000 + int(fy[:2]), 4, 1) <= d <= dt.date(2001 + int(fy[:2]), 3, 31):
            bad.append("date outside the financial year")
        if not v2.num(g("qty")):
            bad.append("quantity blank, zero or unreadable")
        if v2.num(g("sa")) is None:
            bad.append("settlement amount blank or unreadable")
        if v2.num(g("price")) is None:
            bad.append("price blank or unreadable")
        if g("stt") not in (None, "") and v2.num(g("stt")) is None and str(g("stt")).strip():
            bad.append("STT unreadable")
        if not str(g("desc") or "").strip():
            bad.append("description blank")
        for b in bad:
            flag(b, s, d, f"statement row {rno}", hold=True)


def opening_lots(a, main_rows, canon):
    lots = []
    if a.opening:
        for r in read_csv(a.opening):
            s = canon(v2.norm(r["security"]))
            NAMES.setdefault(s, r["security"])
            if r.get("status", "ok") != "ok":
                flag("held in the previous run", s, hold=True)
            lots.append(dict(sec=s, date=v2.to_date(r["purchase_date"]), qty=v2.num(r["quantity"]),
                             unit=v2.num(r["cost_per_unit"]), source=r.get("source") or ""))
    else:
        for r in main_rows:
            if not r.get("open_qty"):
                continue
            s, cost = canon(r["sec"]), r.get("open_cost")
            lots.append(dict(sec=s, date=r.get("open_date"), qty=r["open_qty"],
                             unit=cost / r["open_qty"] if cost else None,
                             source=f"{v2.MAIN_SHEETS[a.fy]} row {r['row']}"))
    for l in lots:
        if not l["date"]:
            flag("opening lot has no purchase date", l["sec"], hold=True)
        if l["unit"] is None or l["qty"] is None:
            flag("opening lot has no cost or quantity", l["sec"], l["date"], hold=True)
    return lots


def check_names(lots, tx_names, aliases, out):
    unknown = sorted({l["sec"] for l in lots} - tx_names - set(aliases))
    if not unknown:
        return
    rows = []
    for s in unknown:
        best = max(tx_names, key=lambda t: difflib.SequenceMatcher(None, s, t).ratio())
        rows.append(dict(variant=NAMES.get(s, s), canonical="", suggestion=NAMES.get(best, best)))
    write_csv(os.path.join(out, "aliases_to_confirm.csv"), ["variant", "canonical", "suggestion"], rows)
    sys.exit(f"STOPPED: {len(unknown)} opening-lot names are in no statement. Fill 'canonical' in "
             f"aliases_to_confirm.csv (repeat the variant if it is a separate security), "
             f"then rerun with --aliases.")


def run(events, lots, ends, rates):
    """FIFO per security. ends = [previous year-end, Q1 end, ...]. Returns realised lines, quarter rows."""
    book = defaultdict(list)
    for i, l in enumerate(lots):
        book[l["sec"]].append(dict(l, i=i, rem=l["qty"]))
    secs = sorted((set(book) | {e["sec"] for e in events}) - set(HELD))
    realised, quarters, needed = [], [], set()
    n = len(lots)
    for s in secs:
        evs = v2.order_events([e for e in events if e["sec"] == s], True)  # buys first within a day
        lines, qrows = [], []
        for qn in range(1, len(ends)):
            prev, end = ends[qn - 1], ends[qn]
            held = {l["i"]: l["rem"] for l in book[s] if l["rem"] > 1e-9}
            r0 = rates.get((s, prev))
            if held:
                needed.add((prev, s))
            prev_ng = None if held and r0 is None else sum(
                held[l["i"]] * (r0 - l["unit"]) for l in book[s] if l["i"] in held)
            ltcg = stcg = rev = 0.0
            rev_ok = True
            for e in (e for e in evs if prev < e["date"] <= end):
                q = abs(e["qty"])
                if e["side"] == "buy":
                    book[s].append(dict(sec=s, date=e["date"], qty=q, rem=q, unit=v3.cost_net(e) / q, i=n,
                                        source=f"{v2.TX_SHEETS[e['fy']]} row {e['seq']}"))
                    n += 1
                    continue
                price, need = v3.proc_net(e) / q, q
                for l in sorted(book[s], key=lambda l: (l["date"], l["i"])):
                    if need <= 1e-9:
                        break
                    take = min(need, l["rem"])
                    if take <= 1e-9:
                        continue
                    gain, long_ = take * (price - l["unit"]), v2.is_long(l["date"], e["date"])
                    ltcg, stcg = ltcg + gain * long_, stcg + gain * (not long_)
                    r = None
                    if l["date"] <= prev:  # reversal only for units held at the previous quarter-end
                        if r0 is None:
                            rev_ok = False
                        else:
                            r = take * (r0 - l["unit"])
                            rev += r
                    lines.append(dict(security=NAMES.get(s, s), quarter=f"Q{qn}", purchase_date=l["date"],
                                      sale_date=e["date"], quantity=take, cost_per_unit=l["unit"],
                                      proceeds_per_unit=price, gain=gain, term="LTCG" if long_ else "STCG",
                                      reversal="" if r is None else r))
                    l["rem"] -= take
                    need -= take
                if need > 1e-9:
                    flag("oversell: sale larger than quantity held", s, e["date"], f"short by {need:g}", hold=True)
                    break
            if s in HELD:
                break
            alive = [l for l in book[s] if l["rem"] > 1e-9]
            r1 = rates.get((s, end))
            if alive:
                needed.add((end, s))
            ng = None if alive and r1 is None else sum(l["rem"] * (r1 - l["unit"]) for l in alive)
            qrows.append(dict(sec=s, security=NAMES.get(s, s), quarter=f"Q{qn}", quarter_end=end,
                              ltcg=ltcg, stcg=stcg, closing_quantity=sum(l["rem"] for l in alive),
                              notional_closing="" if ng is None else ng,
                              notional_movement="" if ng is None or prev_ng is None else ng - prev_ng,
                              reversal=rev if rev_ok else ""))
        if s not in HELD:  # a held security contributes nothing, not even earlier quarters
            realised += lines
            quarters += qrows
    return realised, quarters, book, needed


def compare(main_rows, quarters, canon, ends, rates):
    wb = defaultdict(lambda: dict(ltcg=0.0, stcg=0.0, rev=0.0, blank=0))
    for r in main_rows:
        d = r.get("sale_date")
        if not (d and r.get("sale_qty")):
            continue
        for qn in range(1, len(ends)):
            if ends[qn - 1] < d <= ends[qn]:
                k = wb[(canon(r["sec"]), f"Q{qn}")]
                k["ltcg"] += r.get("ltcg") or 0.0
                k["stcg"] += r.get("stcg") or 0.0
                k["rev"] += r.get("ng_rev") or 0.0
                k["blank"] += r.get("ltcg") is None and r.get("stcg") is None
    eng = {(q["sec"], q["quarter"]): q for q in quarters}
    rows = []
    keys = set(wb) | {k for k, q in eng.items() if q["ltcg"] or q["stcg"]}
    for s, q in sorted(keys):
        if s in HELD:
            continue
        w, e = wb.get((s, q), dict(ltcg=0.0, stcg=0.0, rev=0.0, blank=0)), eng.get((s, q))
        if e is None:
            rows.append(dict(security=NAMES.get(s, s), id=v2.sid(s), quarter=q, workbook_ltcg=w["ltcg"],
                             engine_ltcg="", workbook_stcg=w["stcg"], engine_stcg="",
                             realised="not in engine", reversal=""))
            continue
        if w["blank"] and not (w["ltcg"] or w["stcg"]):
            status = "workbook blank"
        elif not near(w["ltcg"] + w["stcg"], e["ltcg"] + e["stcg"]):
            status = "total differs"
        elif not (near(w["ltcg"], e["ltcg"]) and near(w["stcg"], e["stcg"])):
            status = "total matches, LT/ST split differs"
        else:
            status = "match"
        rev = ""
        if e["reversal"] != "" and status != "workbook blank":
            rev = "match" if near(w["rev"], e["reversal"]) else "differs"
        rows.append(dict(security=NAMES.get(s, s), id=v2.sid(s), quarter=q, workbook_ltcg=w["ltcg"],
                         engine_ltcg=e["ltcg"], workbook_stcg=w["stcg"], engine_stcg=e["stcg"],
                         realised=status, reversal=rev))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--fy", required=True, choices=["24-25", "25-26", "26-27"])
    ap.add_argument("--out", default="./fifo_out")
    ap.add_argument("--opening")
    ap.add_argument("--rates")
    ap.add_argument("--aliases")
    ap.add_argument("--opening-cost", choices=["recorded", "statement"], default="recorded")
    ap.add_argument("--keep-duplicates", action="store_true")
    ap.add_argument("--compare", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    v2.MODE["brk"] = "per_unit"

    aliases = {}
    if a.aliases:
        aliases = {v2.norm(r["variant"]): v2.norm(r["canonical"]) for r in read_csv(a.aliases) if r["canonical"].strip()}
    canon = lambda s: aliases.get(s, s)

    wb = openpyxl.load_workbook(a.file, data_only=True)
    dq_tx, dq_main = defaultdict(Counter), defaultdict(Counter)
    tx = v2.load_tx(wb, dq_tx)
    for e in tx:  # same ID order as the probes, so S001.. line up
        v2.sid(e["sec"])
    main_all = v2.load_main(wb, dq_main)
    for rs in main_all.values():
        for r in rs:
            v2.sid(r["sec"])
    if v2.TX_SHEETS[a.fy] not in wb.sheetnames:
        sys.exit(f"STOPPED: sheet '{v2.TX_SHEETS[a.fy]}' not found.")
    main_rows = main_all.get(a.fy, [])
    if not a.opening:
        cols = {v2.MAIN_COLS[a.fy][k] for k in ("sec", "open_date", "open_qty", "open_cost")}
        wrong = [k for k in dq_main[a.fy] if "MISMATCH" in k and k.split()[3] in cols]
        if wrong or not main_rows:
            sys.exit(f"STOPPED: Main Sheet {a.fy} missing or its columns have moved: {wrong}")
    for e in tx:
        NAMES.setdefault(e["sec"], e["secraw"])
        e["sec"], e["side"] = canon(e["sec"]), v2.classify(e)
    check_raw_rows(wb, a.fy, canon)

    lots = opening_lots(a, main_rows, canon)
    check_names(lots, {e["sec"] for e in tx}, aliases, a.out)

    unique = v3.dedup(tx)
    kept = {id(e) for e in unique}
    for e in tx:
        if e["fy"] == a.fy and id(e) not in kept:
            flag("exact duplicate row " + ("KEPT" if a.keep_duplicates else "excluded"), e["sec"], e["date"],
                 f"statement row {e['seq']}")
    use = tx if a.keep_duplicates else unique
    fy_tx = [e for e in use if e["fy"] == a.fy]
    sides = defaultdict(set)
    events = []
    for e in fy_tx:
        if e["side"] == "other":
            flag("corporate action, needs a ruling", e["sec"], e["date"], e["desc"], hold=True)
            continue
        sides[(e["sec"], e["date"])].add(e["side"])
        if e["sa"] is None or e["gross"] is None or not e["qty"]:
            continue  # already held by check_raw_rows
        events.append(e)
        calc = e["gross"] + (v2.brk(e) if e["side"] == "buy" else -v2.brk(e))
        used = v3.cost_net(e) if e["side"] == "buy" else v3.proc_net(e)
        if abs(calc - used) > 1:
            flag("settlement amount differs from price and brokerage", e["sec"], e["date"],
                 f"statement row {e['seq']}, difference {used - calc:.2f}")
    for (s, d), x in sides.items():
        if len(x) > 1:
            flag("buy and sell on the same day (buy processed first)", s, d)

    hist = defaultdict(lambda: [0.0, 0.0])
    for e in unique:
        if e["side"] == "buy" and e["gross"] is not None and e["qty"]:
            hist[(e["sec"], e["date"])][0] += abs(e["qty"])
            hist[(e["sec"], e["date"])][1] += v3.cost_net(e)
    for l in lots:
        h = hist.get((l["sec"], l["date"]))
        if h and l["unit"] is not None and abs(l["unit"] - h[1] / h[0]) > 0.005 * h[1] / h[0]:
            flag("opening cost differs >0.5% from statement purchase", l["sec"], l["date"],
                 f"recorded {l['unit']:.4f}, statement {h[1] / h[0]:.4f}, using {a.opening_cost}")
            if a.opening_cost == "statement":
                l["unit"] = h[1] / h[0]

    # quantity check against the workbook (flag only; the oversell stop is what holds a security)
    qty = defaultdict(float)
    for e in events:
        qty[(e["sec"], e["side"])] += abs(e["qty"])
    for r in main_rows:
        for side, key in (("buy", "buy_qty"), ("sell", "sale_qty")):
            qty[(canon(r["sec"]), side)] -= r.get(key) or 0.0
    for (s, side), diff in sorted(qty.items()):
        if main_rows and abs(diff) > 0.5:
            flag(f"{side} quantity differs from workbook", s, detail=f"statement minus workbook {diff:g}")

    y = 2000 + int(a.fy[:2])
    ends = [dt.date(y, 3, 31), dt.date(y, 6, 30), dt.date(y, 9, 30), dt.date(y, 12, 31), dt.date(y + 1, 3, 31)]
    last = max((e["date"] for e in fy_tx), default=ends[0])
    ends = [ends[0]] + [end for start, end in zip(ends, ends[1:]) if start < last]
    rates = {}
    if a.rates:
        for r in read_csv(a.rates):
            if v2.num(r["rate"]) is not None:
                rates[(canon(v2.norm(r["security"])), v2.to_date(r["quarter_end"]))] = v2.num(r["rate"])

    realised, quarters, book, needed = run(events, lots, ends, rates)

    path = lambda n: os.path.join(a.out, n)
    write_csv(path("realised_lots.csv"), ["security", "quarter", "purchase_date", "sale_date", "quantity",
              "cost_per_unit", "proceeds_per_unit", "gain", "term", "reversal"], realised)
    write_csv(path("quarter_summary.csv"), ["security", "quarter", "quarter_end", "ltcg", "stcg", "closing_quantity",
              "notional_closing", "notional_movement", "reversal"],
              [{k: v for k, v in q.items() if k != "sec"} for q in quarters])
    register = []
    for s in sorted(set(book) | set(HELD)):
        src = [l for l in lots if l["sec"] == s] if s in HELD else [
            dict(l, qty=l["rem"]) for l in book[s] if l["rem"] > 1e-9]
        status = "HELD - opening position only, not rolled forward" if s in HELD else "ok"
        for l in src or [dict(date="", qty="", unit="")]:
            register.append(dict(security=NAMES.get(s, s), purchase_date=l["date"] or "", quantity=l["qty"],
                                 cost_per_unit=l["unit"], status=status, source=l.get("source", "")))
    write_csv(path("closing_register.csv"), ["security", "purchase_date", "quantity", "cost_per_unit", "status", "source"], register)
    write_csv(path("rates_needed.csv"), ["quarter_end", "security", "rate"],
              [dict(quarter_end=d, security=NAMES.get(s, s), rate=rates.get((s, d), "")) for d, s in sorted(needed)])
    comp = compare(main_rows, quarters, canon, ends, rates) if a.compare else []
    if comp:
        write_csv(path("compare.csv"), list(comp[0]), comp)
    write_csv(path("exceptions.csv"), ["security", "id", "date", "kind", "detail", "holds_security"], EXC)

    out = [f"FIFO engine, FY{a.fy}. Quarters run: {len(ends) - 1}. Opening cost: {a.opening_cost}. "
           f"Duplicates: {'kept' if a.keep_duplicates else 'excluded'}.",
           f"Securities completed: {len({q['sec'] for q in quarters})}; HELD (left out of all results): {len(HELD)}",
           f"Rates supplied: {sum((s, d) in rates for d, s in needed)} of {len(needed)} needed", "", "Held:"]
    out += [f"  {v2.sid(s)}: {'; '.join(sorted(v))}" for s, v in sorted(HELD.items(), key=lambda kv: v2.sid(kv[0]))]
    out += ["", "Exceptions by type:"] + [f"  {n} x {k}" for k, n in Counter(x["kind"] for x in EXC).most_common()]
    if comp:
        out += ["", "Against the workbook (security-quarters, held securities excluded):"]
        for q in sorted({c["quarter"] for c in comp}):
            cnt = Counter(c["realised"] for c in comp if c["quarter"] == q)
            rv = Counter(c["reversal"] for c in comp if c["quarter"] == q and c["reversal"])
            out.append(f"  {q}: " + ", ".join(f"{k}={v}" for k, v in sorted(cnt.items()))
                       + (f" | reversal: {dict(rv)}" if rv else ""))
    text = "\n".join(out)
    with open(path("run_summary.txt"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
