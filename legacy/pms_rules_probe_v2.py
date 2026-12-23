#!/usr/bin/env python3
"""
PMS rules probe v2 (brokerage per unit, undated opening lots, quantity reconciliation).
Answers the open FIFO-calculator questions from the workbook itself,
printing ONLY counts, percentages, ratios, formula SHAPES and anonymised IDs (S001...).

It never prints: security names, amounts, quantities, prices, dates of trades,
or any cell value. Descriptions are printed with security names masked.
One local file maps IDs back to real names and must NOT be shared:  security_id_map.csv

Usage:
    pip install openpyxl
    python pms_rules_probe_v2.py "Unifi_HOLDING STATMENT 30-09-26.xlsx" --out ./probe_out

Share only probe_results_v2.txt (read it once yourself first).
"""
import argparse
import csv
import datetime as dt
import os
import re
import sys
from collections import Counter, defaultdict, deque

import openpyxl
from openpyxl.utils import column_index_from_string as CI

# ----------------------------------------------------------------------------
# CONFIG - edit only if your sheet names / column letters change
# ----------------------------------------------------------------------------
TX_SHEETS = {
    "23-24": "Transaction Statement 23-24",
    "24-25": "Transaction Statement 24-25",
    "25-26": "Transaction Statement 25-26",
    "26-27": "Transaction st 26-27",
}
TX_COLS = dict(desc="A", date="B", sdate="C", sec="D", exch="E", qty="F",
               price="G", brk="H", stt="I", sa="J", net="K")

MAIN_SHEETS = {
    "23-24": "Main Sheet 23-24",
    "24-25": "Main Sheet 24-25",
    "25-26": "Main Sheet 25-26",
    "26-27": "Main Sheet 26-27",
}
_M_NEW = dict(sec="A", open_date="B", open_qty="C", open_cost="D", buy_date="E",
              buy_qty="F", buy_amt="G", sale_date="H", sale_qty="I", sell="J",
              ltcg="K", stcg="L", fv_rate="M", fv="N", ng="O", ng_unit="P", ng_rev="Q")
MAIN_COLS = {
    "23-24": dict(sec="A", buy_date="B", buy_qty="C", buy_amt="D", sale_date="E",
                  sale_qty="F", sell="G", stcg="H", fv_rate="I", fv="J", ng="K"),
    "24-25": dict(sec="A", open_date="B", open_qty="C", open_cost="D", buy_date="E",
                  buy_qty="F", buy_amt="G", sale_date="H", sale_qty="I", sell="J",
                  stcg="K", fv_rate="L", fv="M", ng="N", ng_unit="O", ng_rev="P"),
    "25-26": _M_NEW,
    "26-27": _M_NEW,
}
# header sanity check: expected substring (lower case) per column key
EXPECT = dict(sec="security", open_date="date", open_qty="opening qty",
              open_cost="opening cost", buy_date="tran date", sale_date="sale date",
              sell="sell", ltcg="ltcg", stcg="stcg", fv_rate="fv rate",
              ng_unit="ng/unit", ng_rev="reversal")

HOLDING_SHEET = "HOLDING as on 31.03.25"
LONG_TERM_MONTHS = 12          # rule under test (listed securities, post 23-Jul-2024)
TOL_TIGHT = 0.05               # rupees: rounding tolerance on a single amount
TOL_REL_RATE = 5e-5            # relative tolerance when comparing per-unit rates
MODE = {"brk": "per_unit"}     # set automatically in section 2 (override: --brk-mode)
SENTINEL = dt.date(1900, 1, 1) # date given to opening lots that have no date


def brk(e):
    """Brokerage in rupees for the row under the selected interpretation."""
    return e["brk"] * abs(e["qty"]) if MODE["brk"] == "per_unit" else e["brk"]

# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
OUT = []


def say(s=""):
    OUT.append(s)
    print(s)


def head(t):
    say("")
    say("=" * 78)
    say(t)
    say("=" * 78)


def pct(a, b):
    return "n/a" if not b else f"{100.0 * a / b:.1f}%"


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root
from pmsgains.ledger.names import split_note  # noqa: E402


def to_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        t = v.strip()
        for f in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d/%m/%y"):
            try:
                return dt.datetime.strptime(t, f).date()
            except ValueError:
                pass
    return None


def num(v, c=None, key=""):
    """float or None. Counts text->number coercions in Counter c."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        t = v.strip().replace(",", "")
        if not t:
            return None
        neg = t.startswith("(") and t.endswith(")")
        t = t.strip("()")
        try:
            x = float(t)
        except ValueError:
            if c is not None:
                c[key + "_unparsable_text"] += 1
            return None
        if c is not None:
            c[key + "_text_coerced"] += 1
        return -x if neg else x
    return None


def close(a, b, atol=TOL_TIGHT, rtol=1e-6):
    return abs(a - b) <= max(atol, rtol * max(abs(a), abs(b)))


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    import calendar
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def is_long(buy_d, sale_d):
    return sale_d > add_months(buy_d, LONG_TERM_MONTHS)


def fy_quarter(d):
    q = {4: 1, 5: 1, 6: 1, 7: 2, 8: 2, 9: 2, 10: 3, 11: 3, 12: 3, 1: 4, 2: 4, 3: 4}[d.month]
    fy = d.year if d.month >= 4 else d.year - 1
    return fy, q


SEC_IDS = {}


def sid(n):
    if n not in SEC_IDS:
        SEC_IDS[n] = f"S{len(SEC_IDS) + 1:03d}"
    return SEC_IDS[n]


def find_header(ws, key, col=1, scan=20):
    for r in range(1, min(ws.max_row, scan) + 1):
        v = ws.cell(row=r, column=col).value
        if isinstance(v, str) and v.strip().lower().startswith(key):
            return r
    return None


def top(counter, n=6):
    return counter.most_common(n)


# ----------------------------------------------------------------------------
# formula-shape masker (no numbers, no strings, relative refs only)
# ----------------------------------------------------------------------------
_SHEET = re.compile(r"(?:'[^']*'|[A-Za-z0-9_\.]+)!")
_STR = re.compile(r'"(?:[^"]|"")*"')
_NUM = re.compile(r"(?<![A-Za-z$\d.\[])\d+(?:\.\d+)?")
_REF = re.compile(r"(?<![A-Za-z0-9_.<])(\$?[A-Z]{1,3})(\$?)(\d+)(?![\d(A-Za-z_>])")


def shape(f, own_row):
    f = _STR.sub('"<t>"', f)
    f = _SHEET.sub("<sh>!", f)
    f = _NUM.sub("<n>", f)

    def rep(m):
        col, dollar, row = m.group(1), m.group(2), int(m.group(3))
        if dollar:
            return f"{col}$<abs>"
        off = row - own_row
        return f"{col}{{r}}" if off == 0 else f"{col}{{r{off:+d}}}"
    return _REF.sub(rep, f)


# ----------------------------------------------------------------------------
# loaders
# ----------------------------------------------------------------------------
def load_tx(wb, dq):
    rows = []
    ci = {k: CI(v) - 1 for k, v in TX_COLS.items()}
    for fy, sn in TX_SHEETS.items():
        if sn not in wb.sheetnames:
            dq[fy]["SHEET MISSING"] += 1
            continue
        ws = wb[sn]
        hr = find_header(ws, "transaction description") or 1
        for rno, row in enumerate(ws.iter_rows(min_row=hr + 1, values_only=True), start=hr + 1):
            if not any(x is not None and str(x).strip() != "" for x in row):
                continue
            g = lambda k: row[ci[k]] if ci[k] < len(row) else None
            sec_raw = g("sec")
            if not isinstance(sec_raw, str) or not sec_raw.strip():
                dq[fy]["skipped: security not text (totals/junk)"] += 1
                continue
            d = to_date(g("date"))
            if d is None:
                dq[fy]["skipped: tran date unparsable"] += 1
                continue
            if isinstance(g("date"), str):
                dq[fy]["tran date was text, parsed"] += 1
            q = num(g("qty"), dq[fy], "qty")
            if q is None:
                dq[fy]["skipped: quantity unparsable"] += 1
                continue
            e = dict(fy=fy, seq=rno, desc=str(g("desc") or "").strip(), date=d,
                     sdate=to_date(g("sdate")), secraw=sec_raw.strip(), sec=norm(sec_raw),
                     qty=q, price=num(g("price"), dq[fy], "price"),
                     brk=num(g("brk"), dq[fy], "brkg"), stt=num(g("stt"), dq[fy], "stt"),
                     sa=num(g("sa"), dq[fy], "settle_amt"), net=num(g("net"), dq[fy], "net"))
            for k in ("brk", "stt"):
                if e[k] is None:
                    dq[fy][f"{k} blank -> 0"] += 1
                    e[k] = 0.0
            e["gross"] = abs(q) * e["price"] if e["price"] is not None else None
            dq[fy]["rows loaded"] += 1
            rows.append(e)
    return rows


def classify(e):
    d = e["desc"].lower()
    if re.search(r"buy\s*back|bonus|split|dividend|reinvest|security\s*out|merger|demerger|rights|transfer", d):
        return "other"
    if re.search(r"\bbuy\b|purchase|\bbought\b", d):
        return "buy"
    if re.search(r"\bsell\b|\bsale\b|\bsold\b", d):
        return "sell"
    if d == "":
        return "buy" if e["qty"] > 0 else "sell"
    return "other"


def load_main(wb, dq):
    out = {}
    for fy, sn in MAIN_SHEETS.items():
        if sn not in wb.sheetnames:
            dq[fy]["MAIN SHEET MISSING"] += 1
            continue
        ws = wb[sn]
        cols = MAIN_COLS[fy]
        ci = {k: CI(v) - 1 for k, v in cols.items()}
        hr = find_header(ws, "security") or 1
        # header sanity
        for k, exp in EXPECT.items():
            if k in cols:
                h = ws.cell(row=hr, column=CI(cols[k])).value
                if not (isinstance(h, str) and exp in h.lower()):
                    dq[fy][f"HEADER MISMATCH col {cols[k]} ({k})"] += 1
        rows, cur, name, note = [], None, "", ""
        for rno, row in enumerate(ws.iter_rows(min_row=hr + 1, values_only=True), start=hr + 1):
            g = lambda k: (row[ci[k]] if k in ci and ci[k] < len(row) else None)
            a = g("sec")
            if isinstance(a, str) and a.strip():
                if re.match(r"\s*(grand\s*)?total", a.lower()):
                    dq[fy]["total/subtotal rows ignored"] += 1
                    continue
                name, note = split_note(a)
                cur = norm(name)
            r = dict(fy=fy, row=rno, sec=cur, name=name, note=note)
            for k in cols:
                if k == "sec":
                    continue
                if k.endswith("_date"):
                    r[k] = to_date(g(k))
                    if isinstance(g(k), str) and r[k] is None and str(g(k)).strip():
                        dq[fy][f"{k} text unparsable"] += 1
                else:
                    r[k] = num(g(k), dq[fy], k)
            has_date = any(r.get(k) is not None for k in ("open_date", "buy_date", "sale_date"))
            has_qty = any(r.get(k) for k in ("open_qty", "buy_qty", "sale_qty"))
            r["nodate"] = not has_date
            if cur and (has_date or has_qty):
                if not has_date:
                    dq[fy]["rows with quantity but NO date (kept, flagged)"] += 1
                if r.get("open_qty") and not r.get("open_date"):
                    dq[fy]["opening lots without a date"] += 1
                rows.append(r)
        out[fy] = rows
    return out


# ----------------------------------------------------------------------------
# FIFO / WAC engines
# ----------------------------------------------------------------------------
COST = {"gross": lambda e: e["gross"],
        "gross+brk": lambda e: e["gross"] + brk(e),
        "gross+brk+stt": lambda e: e["gross"] + brk(e) + e["stt"]}
PROC = {"gross": lambda e: e["gross"],
        "gross-brk": lambda e: e["gross"] - brk(e),
        "gross-brk-stt": lambda e: e["gross"] - brk(e) - e["stt"]}


def order_events(ev, purchases_first):
    if purchases_first:
        return sorted(ev, key=lambda e: (e["date"], 0 if e["side"] == "buy" else 1, e["seq"]))
    return sorted(ev, key=lambda e: (e["date"], e["seq"]))


def run_fifo(events, opening, cost_fn, proc_fn, purchases_first=True):
    lots = defaultdict(deque)
    for o in sorted(opening, key=lambda o: o["date"] or SENTINEL):
        lots[o["sec"]].append([o["date"] or SENTINEL, o["qty"], o["unit"]])
    res = defaultdict(lambda: {"stcg": 0.0, "ltcg": 0.0})
    st = Counter()
    over = set()
    for e in order_events([x for x in events if x["side"] in ("buy", "sell")], purchases_first):
        q = abs(e["qty"])
        if q <= 0 or e["gross"] is None:
            continue
        if e["side"] == "buy":
            lots[e["sec"]].append([e["date"], q, cost_fn(e) / q])
            continue
        unit_p = proc_fn(e) / q
        need = q
        while need > 1e-9 and lots[e["sec"]]:
            lot = lots[e["sec"]][0]
            take = min(need, lot[1])
            gain = take * (unit_p - lot[2])
            res[e["sec"]]["ltcg" if is_long(lot[0], e["date"]) else "stcg"] += gain
            if lot[0] == e["date"]:
                st["same_day_units_used"] += take
                st["same_day_lot_consumptions"] += 1
            lot[1] -= take
            need -= take
            if lot[1] <= 1e-9:
                lots[e["sec"]].popleft()
        if need > 1e-9:
            st["oversell_events"] += 1
            over.add(e["sec"])
    return res, st, over


def run_wac(events, opening, cost_fn, proc_fn):
    qty, cost = defaultdict(float), defaultdict(float)
    for o in opening:
        qty[o["sec"]] += o["qty"]
        cost[o["sec"]] += o["qty"] * o["unit"]
    res = defaultdict(float)
    for e in order_events([x for x in events if x["side"] in ("buy", "sell")], True):
        q = abs(e["qty"])
        if q <= 0 or e["gross"] is None:
            continue
        s = e["sec"]
        if e["side"] == "buy":
            qty[s] += q
            cost[s] += cost_fn(e)
        else:
            avg = cost[s] / qty[s] if qty[s] > 1e-9 else 0.0
            res[s] += proc_fn(e) - q * avg
            take = min(q, qty[s])
            cost[s] -= take * avg
            qty[s] -= take
    return res


# ----------------------------------------------------------------------------
# main
# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--out", default="./probe_out_v2")
    ap.add_argument("--brk-mode", choices=["per_unit", "total"], default=None,
                    help="force how Brkg. is read (default: auto-pick in section 2)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    wbv = openpyxl.load_workbook(a.file, data_only=True)
    wbf = openpyxl.load_workbook(a.file, data_only=False)

    dq_tx, dq_main = defaultdict(Counter), defaultdict(Counter)
    tx = load_tx(wbv, dq_tx)
    for e in tx:
        e["side"] = classify(e)
        e["secid"] = sid(e["sec"])
    main_rows = load_main(wbv, dq_main)
    for fy, rs in main_rows.items():
        for r in rs:
            r["secid"] = sid(r["sec"])
    R = {}   # headline results for the final summary

    # ------------------------------------------------------------------ 0
    head("0. DATA QUALITY AND COVERAGE  (what the parser must handle)")
    for fy in TX_SHEETS:
        say(f"Transactions {fy}: " + (", ".join(f"{k}={v}" for k, v in sorted(dq_tx[fy].items())) or "no rows"))
    for fy in MAIN_SHEETS:
        say(f"Main sheet {fy}: " + (", ".join(f"{k}={v}" for k, v in sorted(dq_main[fy].items())) or "clean"))
    tx_secs = {e["sec"] for e in tx}
    main_secs = {r["sec"] for rs in main_rows.values() for r in rs}
    say(f"Distinct securities: transactions={len(tx_secs)}, main sheets={len(main_secs)}, "
        f"main-sheet names found in transactions={len(main_secs & tx_secs)} "
        f"({pct(len(main_secs & tx_secs), len(main_secs))})")
    dup = Counter((e["fy"], e["sec"], e["date"], e["desc"], e["qty"], e["price"]) for e in tx)
    say(f"Exact duplicate transaction rows (same sec/date/desc/qty/price): {sum(v - 1 for v in dup.values() if v > 1)}")

    # ------------------------------------------------------------------ 1
    head("1. TRANSACTION CODING (C2) AND QUANTITY SIGN")
    secnames = sorted({e["secraw"].lower() for e in tx}, key=len, reverse=True)

    def mask(d):
        d = re.sub(r"\s+", " ", d.lower())
        for s in secnames:
            if len(s) > 3:
                d = d.replace(s, "<sec>")
        d = re.sub(r"\d+", "#", d)
        return d[:60]
    descs = Counter(mask(e["desc"]) for e in tx)
    say(f"Distinct description values: {len(descs)}")
    for d, n in top(descs, 25):
        say(f"  {n:>5} x '{d}'")
    say("Side detected by the script (from description):")
    by = defaultdict(Counter)
    for e in tx:
        by[e["side"]]["pos" if e["qty"] > 0 else "neg" if e["qty"] < 0 else "zero"] += 1
    for sd, c in by.items():
        say(f"  {sd:<6}: rows={sum(c.values())}  qty>0={c['pos']}  qty<0={c['neg']}  qty=0={c['zero']}")
    sells = by["sell"]
    R["sign"] = ("SELL qty is NEGATIVE in the statement" if sells["neg"] > sells["pos"]
                 else "SELL qty is POSITIVE in the statement (side comes from description)")
    say(f"  -> {R['sign']}")
    others = Counter(e["fy"] for e in tx if e["side"] == "other")
    say(f"  Rows classed 'other' (corporate actions or unknown wording) per FY: {dict(others) or 'none'}")

    # ------------------------------------------------------------------ 2
    head("2. CHARGES AND AMOUNT BASIS (B1, B2): is Brkg. per unit or a total?")
    combos = [(kb, ks) for kb in (-1, 0, 1) for ks in (-1, 0, 1)]

    def label(kb, ks):
        t = ["base"]
        if kb:
            t.append(("+" if kb > 0 else "-") + "brkg")
        if ks:
            t.append(("+" if ks > 0 else "-") + "STT")
        return " ".join(t)

    def bamt(e, mode):
        return e["brk"] * abs(e["qty"]) if mode == "per_unit" else e["brk"]

    def fit(rows, target, base, mode):
        c = Counter()
        n = 0
        for e in rows:
            t, b = e.get(target), (e["gross"] if base == "gross" else e.get(base))
            if t is None or b is None:
                continue
            n += 1
            B = bamt(e, mode)
            for kb, ks in combos:
                x = abs(b) + kb * B + ks * e["stt"]
                if close(abs(t), x, 1.0, 1e-5):
                    c[(kb, ks)] += 1
        return n, c
    score = {}
    for mode in ("per_unit", "total"):
        say(f"### Brokerage interpreted as: {mode.upper()}  (per_unit = Brkg. x quantity)")
        tot = 0.0
        for sd in ("buy", "sell"):
            rows = [e for e in tx if e["side"] == sd]
            say(f"--- {sd.upper()} rows (n={len(rows)})")
            for tname, tkey, bkey in (("Settlement Amount vs qty*price", "sa", "gross"),
                                      ("Net vs Settlement Amount", "net", "sa"),
                                      ("Net vs qty*price", "net", "gross")):
                n, c = fit(rows, tkey, bkey, mode)
                best = c.most_common(2)
                txt = "; ".join(f"{label(*k)} fits {pct(v, n)}" for k, v in best) or "no fit"
                say(f"  {tname:<32} n={n:<5} best: {txt}")
                if mode == "per_unit":
                    R[f"fit_{sd}_{tkey}_{bkey}"] = txt
                if tkey == "sa" and best and n:
                    tot += best[0][1] / n
        score[mode] = tot
    if a.brk_mode:
        MODE["brk"] = a.brk_mode
        say(f"Brokerage mode FORCED by --brk-mode: {a.brk_mode}")
    else:
        MODE["brk"] = max(score, key=score.get)
        say(f"Brokerage mode SELECTED (higher Settlement-Amount fit): {MODE['brk']}  scores={ {k: round(v, 2) for k, v in score.items()} }")
    R["brk_mode"] = MODE["brk"]
    say("(a match = within 1 rupee or 0.001%; 'base' = quantity x price)")

    # ------------------------------------------------------------------ 3
    head("3. WHICH BASIS DOES THE MAIN SHEET USE FOR COST AND SALE VALUE?")
    say(f"Per-unit rate in Main sheet vs per-unit rate from the transaction with the same security+date. Brokerage mode: {MODE['brk']}.")
    txidx = defaultdict(list)
    for e in tx:
        if e["side"] in ("buy", "sell") and e["gross"] is not None and abs(e["qty"]) > 0:
            txidx[(e["sec"], e["date"], e["side"])].append(e)

    def basis_test(fy, kind):
        rows = main_rows.get(fy, [])
        n = matched_any = 0
        c = Counter()
        for r in rows:
            if kind == "buy":
                d, q, amt = r.get("buy_date"), r.get("buy_qty"), r.get("buy_amt")
            else:
                d, q, amt = r.get("sale_date"), r.get("sale_qty"), r.get("sell")
            if not (d and q and amt):
                continue
            cands = txidx.get((r["sec"], d, kind))
            n += 1
            if not cands:
                continue
            matched_any += 1
            unit = amt / q
            hit = set()
            for e in cands:
                qq = abs(e["qty"])
                for kb, ks in combos:
                    u = (e["gross"] + kb * brk(e) + ks * e["stt"]) / qq
                    if abs(unit - u) <= max(1e-3, TOL_REL_RATE * abs(u)):
                        hit.add(label(kb, ks))
                for nm, v in (("statement Net / qty", e.get("net")), ("statement Settlement Amt / qty", e.get("sa"))):
                    if v is not None and abs(unit - abs(v) / qq) <= max(1e-3, TOL_REL_RATE * unit):
                        hit.add(nm)
            for h in hit:
                c[h] += 1
        return n, matched_any, c
    for kind in ("buy", "sell"):
        agg_n = agg_m = 0
        agg = Counter()
        for fy in MAIN_SHEETS:
            n, m, c = basis_test(fy, kind)
            agg_n += n
            agg_m += m
            agg.update(c)
            if n:
                best = ", ".join(f"{k} {pct(v, m)}" for k, v in c.most_common(3)) or "none"
                say(f"  {kind:<4} {fy}: rows={n}, matched a same-day transaction={m} ({pct(m, n)}); best: {best}")
        R[f"main_basis_{kind}"] = ", ".join(f"{k} {pct(v, agg_m)}" for k, v in agg.most_common(3)) or "no match"
        say(f"  {kind.upper()} OVERALL basis -> {R[f'main_basis_{kind}']}")

    # ------------------------------------------------------------------ 4
    head("4. SAME-DAY TRADES (B8) AND PROCESSING ORDER")
    bs = defaultdict(lambda: {"buy": 0.0, "sell": 0.0, "first": None})
    for e in tx:
        if e["side"] in ("buy", "sell"):
            k = (e["sec"], e["date"])
            bs[k][e["side"]] += abs(e["qty"])
            if bs[k]["first"] is None:
                bs[k]["first"] = e["side"]
    both = [k for k, v in bs.items() if v["buy"] and v["sell"]]
    sqr = [k for k in both if abs(bs[k]["buy"] - bs[k]["sell"]) < 1e-9]
    sfirst = [k for k in both if bs[k]["first"] == "sell"]
    say(f"Security-days: {len(bs)};  with BOTH a buy and a sell: {len(both)}")
    say(f"  fully squared off same day (buy qty == sell qty): {len(sqr)}")
    say(f"  where the SELL row appears before the BUY row in the sheet: {len(sfirst)}")
    R["sameday_both"], R["sameday_sqr"] = len(both), len(sqr)
    by_fy = Counter(k[1].year for k in both)
    say(f"  same-day pairs by calendar year: {dict(sorted(by_fy.items()))}")

    # ------------------------------------------------------------------ 5
    head("5. CORPORATE ACTIONS (B7)")
    oth = [e for e in tx if e["side"] == "other"]
    say(f"Rows not buy/sell: {len(oth)}")
    for d, n in top(Counter(mask(e["desc"]) for e in oth), 15):
        say(f"  {n:>4} x '{d}'")
    z = sum(1 for e in oth if not e["price"])
    say(f"  of which zero/blank unit price: {z};  zero settlement amount: {sum(1 for e in oth if not e['sa'])}")
    zb = [e for e in tx if e["side"] == "buy" and not e["price"]]
    say(f"Buy-coded rows with zero price (possible bonus/free units): {len(zb)}")
    say("Pivot-sheet columns (structure only): Buyback Shares, Dividend Reinvest, Security out exist in "
        "Sheet1/Sheet4/Sheet6 with a handful of entries each.")
    R["ca"] = f"{len(oth)} non-buy/sell rows, {len(zb)} zero-price buys"

    # ------------------------------------------------------------------ 6
    head("6. LONG-TERM THRESHOLD ACTUALLY USED (B3), row by row in the Main sheets")
    for fy in ("23-24", "24-25", "25-26", "26-27"):
        rows = main_rows.get(fy, [])
        L, S = [], []
        bad_secs = set()
        for r in rows:
            sd = r.get("sale_date")
            bd = r.get("buy_date") or r.get("open_date")
            if not sd or not bd:
                continue
            days = (sd - bd).days
            lt, st = r.get("ltcg"), r.get("stcg")
            if lt:
                L.append((days, is_long(bd, sd), r["secid"]))
            if st:
                S.append((days, is_long(bd, sd), r["secid"]))
        if not (L or S):
            continue
        l_bad = [x for x in L if not x[1]]
        s_bad = [x for x in S if x[1]]
        say(f"{fy}: LTCG rows={len(L)}  STCG rows={len(S)}")
        if L:
            say(f"   shortest holding booked as LTCG: {min(x[0] for x in L)} days; "
                f"LTCG rows that are NOT >12 months by my rule: {len(l_bad)}")
        if S:
            say(f"   longest holding booked as STCG: {max(x[0] for x in S)} days; "
                f"STCG rows that ARE >12 months by my rule: {len(s_bad)}")
        if l_bad or s_bad:
            say("   misfit rows, holding days: LTCG-but-short " + str(sorted(x[0] for x in l_bad)[:12]) +
                " | STCG-but-long " + str(sorted(x[0] for x in s_bad)[:12]))
        bad_ids = sorted({x[2] for x in l_bad + s_bad})
        if bad_ids:
            say(f"   securities with disagreeing rows (see security_id_map.csv): {', '.join(bad_ids[:15])}")
        R[f"lt_{fy}"] = f"LTCG misfits={len(l_bad)}/{len(L)}, STCG misfits={len(s_bad)}/{len(S)}"
    say("(Purchase date per row = Tran Date if present, else the opening lot Date.)")

    # ------------------------------------------------------------------ 7
    head("7. QUARTER-END DATES AND RATE DATES (B4)")
    ws = wbv[HOLDING_SHEET] if HOLDING_SHEET in wbv.sheetnames else None
    hdr_dates = []
    if ws:
        hr = find_header(ws, "security", 1) or 1
        for c in ws[hr]:
            if isinstance(c.value, str) and re.search(r"fv rate", c.value.lower()):
                m = re.search(r"(\d{2})\.(\d{2})\.(\d{2,4})", c.value)
                if m:
                    yy = int(m.group(3))
                    yy = yy + 2000 if yy < 100 else yy
                    hdr_dates.append(dt.date(yy, int(m.group(2)), int(m.group(1))))
    tx_dates = sorted({e["date"] for e in tx})
    import calendar

    def qends(y0, y1):
        for y in range(y0, y1 + 1):
            for m in (3, 6, 9, 12):
                yield dt.date(y, m, calendar.monthrange(y, m)[1])
    say(f"Rate-date headers found in HOLDING sheet: {len(hdr_dates)}")
    for h in sorted(set(hdr_dates)):
        nearest = min(qends(2023, 2027), key=lambda q: abs((q - h).days))
        say(f"  header date {h.isoformat()} ({h.strftime('%a')}): {abs((nearest - h).days)} days from calendar quarter-end {nearest.isoformat()} ({nearest.strftime('%a')})")
    say("Calendar quarter-end | weekday | days back to last date with a transaction | rate-date header found in HOLDING sheet")
    for qe in qends(2024, 2026):
        prior = [d for d in tx_dates if d <= qe]
        gap = (qe - prior[-1]).days if prior else None
        hit = [h for h in hdr_dates if abs((h - qe).days) <= 7]
        hd = f"{hit[0].isoformat()} ({(qe - hit[0]).days}d before, {hit[0].strftime('%a')})" if hit else "-"
        say(f"  {qe} | {qe.strftime('%a')} | gap={gap} | {hd}")
    R["qend"] = f"{len(hdr_dates)} rate-date headers; differing from calendar quarter-end: " \
                f"{sum(1 for h in hdr_dates if h not in set(qends(2023, 2027)))}; on weekends: {sum(1 for h in hdr_dates if h.weekday() >= 5)}"
    say("Reading: a header date earlier than the calendar quarter-end on a weekday means a holiday-adjusted "
        "'last trading day'; the workbook then follows last-trading-day, not 31st/30th.")

    # ------------------------------------------------------------------ 8
    head("8. OPENING LOTS: ORIGINAL COST OR YEAR-END RATE? (B6)")
    prev = {"24-25": "23-24", "25-26": "24-25", "26-27": "25-26"}
    all_buy_units = defaultdict(set)
    for e in tx:
        if e["side"] == "buy" and e["gross"] and abs(e["qty"]):
            for kb, ks in combos:
                all_buy_units[(e["sec"], e["date"])].add(round((e["gross"] + kb * brk(e) + ks * e["stt"]) / abs(e["qty"]), 3))
    for fy, pfy in prev.items():
        rows = [r for r in main_rows.get(fy, []) if r.get("open_date") and r.get("open_qty") and r.get("open_cost")]
        if not rows:
            continue
        fvset = defaultdict(set)
        for r in main_rows.get(pfy, []):
            if r.get("fv_rate"):
                fvset[r["sec"]].add(round(r["fv_rate"], 3))
        n = len(rows)
        c_buy = c_fv = c_none = c_ye = 0
        for r in rows:
            unit = r["open_cost"] / r["open_qty"]
            m_buy = any(abs(unit - u) <= max(1e-3, TOL_REL_RATE * u) for u in all_buy_units.get((r["sec"], r["open_date"]), ()))
            m_fv = any(abs(unit - u) <= max(1e-3, TOL_REL_RATE * u) for u in fvset.get(r["sec"], ()))
            c_buy += m_buy
            c_fv += m_fv and not m_buy
            c_none += not (m_buy or m_fv)
            d = r["open_date"]
            c_ye += (d.month == 3 and d.day >= 24)
        say(f"{fy}: opening rows={n}")
        say(f"   unit cost equals a transaction price on that opening Date: {pct(c_buy, n)}")
        say(f"   equals prior-FY year-end FV rate (and not a purchase price): {pct(c_fv, n)}")
        say(f"   equals neither (averaged/typed/lots from before data): {pct(c_none, n)}")
        say(f"   opening Date is a late-March (year-end) date: {pct(c_ye, n)}")
        R[f"open_{fy}"] = f"purchase-price match {pct(c_buy, n)}, year-end-rate match {pct(c_fv, n)}, year-end dated {pct(c_ye, n)}"

    # ------------------------------------------------------------------ 9
    head("9. NOTIONAL GAIN AND REVERSAL MECHANICS (A3, A4)")
    for fy in ("24-25", "25-26", "26-27"):
        rows = main_rows.get(fy, [])
        if not rows:
            continue
        n1 = m1 = m1n = 0
        n2 = mo = mb = 0
        same_q_rev = same_q_norev = prior_q_rev = prior_q_norev = 0
        for r in rows:
            q, u, rv = r.get("sale_qty"), r.get("ng_unit"), r.get("ng_rev")
            if q and u is not None and rv is not None and r.get("sale_date"):
                n1 += 1
                if close(rv, q * u, 0.5, 1e-4):
                    m1 += 1
                elif close(rv, -q * u, 0.5, 1e-4):
                    m1n += 1
            fvr, nu = r.get("fv_rate"), r.get("ng_unit")
            if fvr is not None and nu is not None:
                uc = []
                if r.get("open_qty") and r.get("open_cost"):
                    uc.append(("o", r["open_cost"] / r["open_qty"]))
                if r.get("buy_qty") and r.get("buy_amt"):
                    uc.append(("b", r["buy_amt"] / r["buy_qty"]))
                if uc:
                    n2 += 1
                    for tag, x in uc:
                        if abs((fvr - x) - nu) <= max(0.01, 1e-4 * abs(nu)):
                            mo += tag == "o"
                            mb += tag == "b"
                            break
            sd, bd, rv2 = r.get("sale_date"), r.get("buy_date"), r.get("ng_rev")
            if sd and bd and rv2 is not None:
                sameq = fy_quarter(sd) == fy_quarter(bd)
                if sameq:
                    if abs(rv2) > 0.005:
                        same_q_rev += 1
                    else:
                        same_q_norev += 1
                else:
                    if abs(rv2) > 0.005:
                        prior_q_rev += 1
                    else:
                        prior_q_norev += 1
        say(f"{fy}:")
        say(f"   reversal = Sale Qty x NG/Unit : {pct(m1, n1)} of {n1} rows  (opposite sign: {pct(m1n, n1)})")
        say(f"   NG/Unit = FV rate - unit cost  : opening-cost basis {pct(mo, n2)}, purchase-cost basis {pct(mb, n2)} of {n2} rows")
        say(f"   lots bought in SAME quarter as the sale: reversal booked={same_q_rev}, none={same_q_norev}  <- rule A4 says none")
        say(f"   lots bought in an EARLIER quarter:       reversal booked={prior_q_rev}, none={prior_q_norev}")
        R[f"ng_{fy}"] = f"rev=qty*NG/unit {pct(m1, n1)}; same-quarter lots with reversal={same_q_rev}"

    # ------------------------------------------------------------------ 10
    head("10. QUANTITY RECONCILIATION per security (is the data complete before we cost anything?)")
    tx_dedup, seen_k = [], set()
    for e in tx:
        k = (e["fy"], e["sec"], e["date"], e["desc"], e["qty"], e["price"])
        if k not in seen_k:
            seen_k.add(k)
            tx_dedup.append(e)

    def tx_qty(rows, fy):
        b, sl, adj = defaultdict(float), defaultdict(float), defaultdict(float)
        for e in rows:
            if e["fy"] != fy:
                continue
            q = abs(e["qty"])
            if e["side"] == "buy":
                b[e["sec"]] += q
            elif e["side"] == "sell":
                sl[e["sec"]] += q
            else:
                d = e["desc"].lower()
                if re.search(r"bonus|reinvest", d):
                    adj[e["sec"]] += q
                elif re.search(r"buy\s*back|security\s*out", d):
                    adj[e["sec"]] -= q
        return b, sl, adj

    def wb_qty(fy, strict):
        ob, bq, sq = defaultdict(float), defaultdict(float), defaultdict(float)
        for r in main_rows.get(fy, []):
            if strict and r.get("nodate"):
                continue
            if r.get("open_qty"):
                ob[r["sec"]] += r["open_qty"]
            if r.get("buy_qty"):
                bq[r["sec"]] += r["buy_qty"]
            if r.get("sale_qty"):
                sq[r["sec"]] += r["sale_qty"]
        return ob, bq, sq

    def agree(m1, m2, tol=0.5):
        keys = {k for k in list(m1) + list(m2) if abs(m1.get(k, 0)) > 1e-9 or abs(m2.get(k, 0)) > 1e-9}
        ok = sum(1 for k in keys if abs(m1.get(k, 0) - m2.get(k, 0)) <= tol)
        return ok, len(keys), sorted(sid(k) for k in keys if abs(m1.get(k, 0) - m2.get(k, 0)) > tol)
    clean = {}
    for fy in ("24-25", "25-26", "26-27"):
        if fy not in main_rows:
            continue
        say(f"--- {fy}")
        undated = sum(1 for r in main_rows[fy] if r.get("open_qty") and not r.get("open_date"))
        say(f"   opening lots without a date: {undated} of {sum(1 for r in main_rows[fy] if r.get('open_qty'))}")
        best_sell = None
        for strict in (True, False):
            _, wbq, wsq = wb_qty(fy, strict)
            for dname, rows in (("all tx rows", tx), ("de-duplicated tx", tx_dedup)):
                tb, ts, _adj = tx_qty(rows, fy)
                okb, nb, _ = agree(wbq, tb)
                oks, ns, bad = agree(wsq, ts)
                say(f"   workbook {'dated rows only' if strict else 'all rows'} vs {dname:<17}: "
                    f"buy qty matches {okb}/{nb}; sell qty matches {oks}/{ns}")
                if best_sell is None or oks > best_sell[0]:
                    best_sell = (oks, ns, bad)
        say(f"   securities whose SELL qty differs (best variant): {', '.join(best_sell[2][:20]) or 'none'}")
        clean[fy] = {k for k in {r['sec'] for r in main_rows[fy]} if sid(k) not in set(best_sell[2])}
    say("Roll-forward: this year's opening + buys - sells should equal next year's opening.")
    for fy, nxt in (("24-25", "25-26"), ("25-26", "26-27")):
        if fy not in main_rows or nxt not in main_rows:
            continue
        ob, _, _ = wb_qty(fy, False)
        nob, _, _ = wb_qty(nxt, False)
        _, wbq, wsq = wb_qty(fy, False)
        wb_roll = {k: ob.get(k, 0) + wbq.get(k, 0) - wsq.get(k, 0) for k in set(ob) | set(wbq) | set(wsq)}
        tb, ts, adj = tx_qty(tx, fy)
        tx_roll = {k: ob.get(k, 0) + tb.get(k, 0) - ts.get(k, 0) for k in set(ob) | set(tb) | set(ts)}
        tx_roll_adj = {k: tx_roll.get(k, 0) + adj.get(k, 0) for k in tx_roll}
        o1, n1, b1 = agree(wb_roll, nob)
        o2, n2, b2 = agree(tx_roll, nob)
        o3, n3, b3 = agree(tx_roll_adj, nob)
        say(f"   {fy} -> {nxt}: workbook's own roll-forward matches {o1}/{n1}; "
            f"statement-based {o2}/{n2}; statement-based incl. corporate actions {o3}/{n3}")
        if b3:
            say(f"      still differing: {', '.join(b3[:20])}")
        R[f"roll_{fy}"] = f"workbook {o1}/{n1}, statements {o2}/{n2}, statements+corp actions {o3}/{n3}"
    R["recon"] = "; ".join(f"{fy}: {len(v)} securities with sell qty agreeing" for fy, v in clean.items())

    # ------------------------------------------------------------------ 11
    head("11. WHICH COST METHOD MATCHES YOUR WORKBOOK GAINS? (FIFO vs weighted average)")
    say(f"Brokerage mode: {MODE['brk']}. Compared per security (LTCG+STCG), tolerance 0.5% or 1 rupee.")
    say("'clean' = sell quantities agree with the statements AND FIFO never oversells that security.")
    best_overall = []
    for fy in ("24-25", "25-26", "26-27"):
        mrows = main_rows.get(fy, [])
        if not mrows:
            continue
        opening = [dict(sec=r["sec"], date=r.get("open_date"), qty=r["open_qty"], unit=r["open_cost"] / r["open_qty"])
                   for r in mrows if r.get("open_qty") and r.get("open_cost")]
        ev = [e for e in tx if e["fy"] == fy]
        wb_sec = defaultdict(lambda: {"l": 0.0, "s": 0.0})
        nsale = 0
        for r in mrows:
            if r.get("sale_date") and r.get("sale_qty"):
                nsale += 1
                wb_sec[r["sec"]]["l"] += r.get("ltcg") or 0.0
                wb_sec[r["sec"]]["s"] += r.get("stcg") or 0.0
        if not wb_sec:
            continue
        wl = sum(v["l"] for v in wb_sec.values())
        ws_ = sum(v["s"] for v in wb_sec.values())
        say(f"{fy}: workbook sale rows={nsale}, securities with sales={len(wb_sec)}, opening lots={len(opening)} "
            f"(undated: {sum(1 for o in opening if not o['date'])})")
        table = []
        for cn, cf in COST.items():
            for pn, pf in PROC.items():
                f_res, f_st, over = run_fifo(ev, opening, cf, pf, True)
                w_res = run_wac(ev, [dict(o, date=o["date"] or SENTINEL) for o in opening], cf, pf)
                for meth, get in (("FIFO", lambda s_: f_res[s_]["ltcg"] + f_res[s_]["stcg"] if s_ in f_res else 0.0),
                                  ("AVG ", lambda s_: w_res.get(s_, 0.0))):
                    ok = tot = cok = ctot = 0
                    badids = []
                    for s_, v in wb_sec.items():
                        good = close(v["l"] + v["s"], get(s_), 1.0, 0.005)
                        ok += good
                        tot += 1
                        if not good:
                            badids.append(sid(s_))
                        if s_ in clean.get(fy, set()) and s_ not in over:
                            ctot += 1
                            cok += good
                    extra = ""
                    if meth == "FIFO":
                        fl = sum(f_res[s_]["ltcg"] for s_ in wb_sec if s_ in f_res)
                        fs = sum(f_res[s_]["stcg"] for s_ in wb_sec if s_ in f_res)
                        extra = (f"  LTCG ratio={fl / wl:.3f}" if abs(wl) > 1 else "") + \
                                (f"  STCG ratio={fs / ws_:.3f}" if abs(ws_) > 1 else "")
                    table.append((cok / ctot if ctot else -1, ok, tot, cok, ctot, meth, cn, pn, badids, extra, len(over)))
        table.sort(key=lambda t: (-t[0], -t[1]))
        for rate, ok, tot, cok, ctot, meth, cn, pn, badids, extra, nover in table[:6]:
            say(f"   {meth} cost={cn:<14} proceeds={pn:<14} clean {cok}/{ctot}  all {ok}/{tot}{extra}")
        b = table[0]
        best_overall.append((fy, b[5], b[6], b[7], b[3], b[4]))
        say(f"   securities FIFO oversells under best combo: {b[10]}")
        if b[8]:
            say(f"   mismatching securities for best combo: {', '.join(b[8][:20])}")
    if best_overall:
        R["method"] = "; ".join(f"{fy}: {m.strip()} / cost={c} / proceeds={p} (clean {ok}/{tot})"
                                for fy, m, c, p, ok, tot in best_overall)

    # ------------------------------------------------------------------ 12
    head("12. SAME-DAY ORDERING EFFECT AND OVERSELL CHECK ON THE ACTUAL DATA")
    for fy in ("24-25", "25-26", "26-27"):
        mrows = main_rows.get(fy, [])
        opening = [dict(sec=r["sec"], date=r.get("open_date"), qty=r["open_qty"], unit=r["open_cost"] / r["open_qty"])
                   for r in mrows if r.get("open_qty") and r.get("open_cost")]
        ev = [e for e in tx if e["fy"] == fy]
        if not ev or not opening:
            continue
        cf, pf = COST["gross"], PROC["gross"]
        _, a1, o1 = run_fifo(ev, opening, cf, pf, True)
        _, a2, o2 = run_fifo(ev, opening, cf, pf, False)
        say(f"{fy}: oversell events -> purchases-first: {a1['oversell_events']} ({len(o1)} securities), "
            f"sheet order: {a2['oversell_events']} ({len(o2)} securities); "
            f"consumptions of a same-day lot: {a1['same_day_lot_consumptions']}")
    first_sell = 0
    seen = set()
    for e in sorted((x for x in tx if x["side"] in ("buy", "sell")), key=lambda e: (e["date"], e["seq"])):
        if e["side"] == "buy":
            seen.add(e["sec"])
        elif e["sec"] not in seen:
            first_sell += 1
            seen.add(e["sec"])
    say(f"Securities whose first-ever transaction in the data is a sell: {first_sell}")
    R["first_sell"] = first_sell

    # ------------------------------------------------------------------ 12
    head("13. HOW THE WORKBOOK COMPUTES THINGS (formula shapes, numbers masked)")
    say("{r}=same row, {r-1}=row above, <n>=a typed number, <sh>=another sheet. Counts are cells.")
    for fy in ("24-25", "25-26", "26-27"):
        sn = MAIN_SHEETS[fy]
        if sn not in wbf.sheetnames:
            continue
        wsf = wbf[sn]
        cols = MAIN_COLS[fy]
        hr = find_header(wsf, "security") or 1
        say(f"--- {sn}")
        for k in ("open_cost", "buy_amt", "sell", "ltcg", "stcg", "fv", "ng", "ng_unit", "ng_rev"):
            if k not in cols:
                continue
            ci = CI(cols[k])
            c = Counter()
            for rno in range(hr + 1, wsf.max_row + 1):
                v = wsf.cell(row=rno, column=ci).value
                if isinstance(v, str) and v.startswith("="):
                    c[shape(v, rno)[:90]] += 1
                elif isinstance(v, (int, float)):
                    c["<typed number>"] += 1
            if c:
                say(f"  {k} [{cols[k]}]: " + " | ".join(f"{n}x {p}" for p, n in top(c, 4)))
    for fy in ("24-25", "25-26", "26-27"):
        sn = TX_SHEETS[fy]
        if sn in wbf.sheetnames:
            wsf = wbf[sn]
            c = Counter()
            for rno in range(2, wsf.max_row + 1):
                v = wsf.cell(row=rno, column=CI(TX_COLS["net"])).value
                if isinstance(v, str) and v.startswith("="):
                    c[shape(v, rno)] += 1
                elif isinstance(v, (int, float)):
                    c["<typed number>"] += 1
            say(f"--- {sn} Net column: " + " | ".join(f"{n}x {p}" for p, n in top(c, 4)))

    # ------------------------------------------------------------------ ANSWERS
    head("ANSWER SHEET: paste this section back")
    qa = [
        ("Brokerage interpretation", R.get("brk_mode")),
        ("C2  Sell quantity sign", R.get("sign")),
        ("C2  Non buy/sell codes", R.get("ca")),
        ("B1  Cost basis used in Main sheets (buys)", R.get("main_basis_buy")),
        ("B2  Sale basis used in Main sheets (sells)", R.get("main_basis_sell")),
        ("B1  Statement SA (buy) fits", R.get("fit_buy_sa_gross")),
        ("B2  Statement SA (sell) fits", R.get("fit_sell_sa_gross")),
        ("B3  Long-term test 24-25", R.get("lt_24-25")),
        ("B3  Long-term test 25-26", R.get("lt_25-26")),
        ("B3  Long-term test 26-27", R.get("lt_26-27")),
        ("B4  Rate dates", R.get("qend")),
        ("B6  Opening lots 25-26", R.get("open_25-26")),
        ("B6  Opening lots 26-27", R.get("open_26-27")),
        ("B8  Same-day buy+sell security-days", f"{R.get('sameday_both')} (squared off: {R.get('sameday_sqr')})"),
        ("A4  Reversal mechanics 25-26", R.get("ng_25-26")),
        ("A4  Reversal mechanics 26-27", R.get("ng_26-27")),
        ("Qty reconciliation", R.get("recon")),
        ("Roll-forward 24-25 -> 25-26", R.get("roll_24-25")),
        ("Roll-forward 25-26 -> 26-27", R.get("roll_25-26")),
        ("Cost method (best fit, clean securities)", R.get("method")),
        ("Opening position gap", f"{R.get('first_sell')} securities start with a sell in the data"),
    ]
    for k, v in qa:
        say(f"{k:<44}: {v}")

    with open(os.path.join(a.out, "probe_results_v2.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(OUT))
    with open(os.path.join(a.out, "security_id_map.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "normalised_name (LOCAL ONLY - DO NOT SHARE)"])
        for n, i in SEC_IDS.items():
            w.writerow([i, n])
    say("")
    say(f"Saved probe_results_v2.txt (shareable after your review) and security_id_map.csv (keep private) in {a.out}")


if __name__ == "__main__":
    main()
