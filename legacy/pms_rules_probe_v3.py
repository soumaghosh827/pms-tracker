#!/usr/bin/env python3
"""
PMS rules probe v3: HOW does the workbook allocate sales to lots?

Needs pms_rules_probe_v2.py in the SAME folder (it reuses its loaders).

Usage:
    python pms_rules_probe_v3.py "Unifi_HOLDING STATMENT 30-09-26.xlsx" --fy 25-26 --out ./probe_out_v3

Shareable : probe_results_v3.txt (counts, percentages, ratios, anonymised IDs S001.. only;
            read it once yourself first; IDs match v2 for the same workbook)
LOCAL ONLY: fy<..>_allocation_detail_LOCAL_ONLY.csv  (real dates, quantities, unit costs
            per differing sale, for you and your colleague to inspect. Do NOT share.)
            security_id_map.csv (maps S001.. back to names. Do NOT share.)

Questions answered
  A. For each workbook sale, did it take the OLDEST lot still available (FIFO)? If not,
     what did it take instead (newer lot, higher/lower cost, effect on long/short term)?
  B. Which allocation rule reproduces the workbook's gains: FIFO, LIFO, highest-cost-first,
     lowest-cost-first or weighted average? (clean securities only)
  C. Why do next year's opening quantities not match this year's closing?
"""
import argparse
import csv
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import openpyxl
import pms_rules_probe_v2 as v2
from pms_rules_probe_v2 import say, head, pct, close, is_long, sid, SENTINEL

TOL_Q = 0.5            # quantity tolerance (units)
TOL_C = 0.005          # relative cost tolerance (0.5%)
NEXT_FY = {"23-24": "24-25", "24-25": "25-26", "25-26": "26-27"}


# ----------------------------------------------------------------------------
# basis (rule book CH3): Net = Settlement Amount -/+ STT, rebuilt from the row
# ----------------------------------------------------------------------------
def cost_net(e):
    return e["sa"] - e["stt"] if e["sa"] is not None else e["gross"] + v2.brk(e)


def proc_net(e):
    return e["sa"] + e["stt"] if e["sa"] is not None else e["gross"] - v2.brk(e)


def dedup(tx):
    seen, out = set(), []
    for e in tx:
        k = (e["fy"], e["sec"], e["date"], e["desc"], e["qty"], e["price"])
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


def row_lot(r):
    """The lot a Main-sheet row refers to: opening lot first, else the buy on the row."""
    if r.get("open_qty") and r.get("open_cost"):
        return "open", r.get("open_date") or SENTINEL, r["open_qty"], r["open_cost"] / r["open_qty"]
    if r.get("buy_qty") and r.get("buy_amt"):
        return "buy", r.get("buy_date") or SENTINEL, r["buy_qty"], r["buy_amt"] / r["buy_qty"]
    return None


def wb_sale_rows(rows):
    out, st = [], Counter()
    for r in rows:
        if not (r.get("sale_date") and r.get("sale_qty")):
            continue
        st["workbook sale rows"] += 1
        if r.get("open_qty") and r.get("buy_qty"):
            st["  rows carrying BOTH an opening lot and a buy (opening taken as the lot)"] += 1
        lot = row_lot(r)
        if lot is None:
            st["  sale rows with NO lot on the row (continuation rows), left out of test A"] += 1
            continue
        st["  sale rows on an opening lot" if lot[0] == "open" else "  sale rows on a buy lot"] += 1
        if r["sale_qty"] > lot[2] + TOL_Q:
            st["  sale qty larger than the lot qty on the same row"] += 1
        out.append(dict(sec=r["sec"], sale_date=r["sale_date"], sale_qty=r["sale_qty"],
                        src=lot[0], lot_date=lot[1], lot_qty=lot[2], unit=lot[3]))
    return out, st


def build_state(mrows, tx_fy):
    """Lots a sale could draw on: workbook opening lots + that year's statement buys (per day)."""
    state, n = defaultdict(list), 0
    for r in mrows:
        if r.get("open_qty") and r.get("open_cost"):
            state[r["sec"]].append(dict(i=n, date=r.get("open_date") or SENTINEL, rem=r["open_qty"],
                                        unit=r["open_cost"] / r["open_qty"]))
            n += 1
    day = defaultdict(lambda: [0.0, 0.0])
    for e in tx_fy:
        if e["side"] == "buy" and e["gross"] is not None and abs(e["qty"]) > 0:
            day[(e["sec"], e["date"])][0] += abs(e["qty"])
            day[(e["sec"], e["date"])][1] += cost_net(e)
    for (sec, d), (q, c) in sorted(day.items(), key=lambda kv: kv[0][1]):
        state[sec].append(dict(i=n, date=d, rem=q, unit=c / q))
        n += 1
    return state


def wavg(take, lots_by_id, f):
    t = sum(take.values())
    return sum(q * f(lots_by_id[i]) for i, q in take.items()) / t if t else 0.0


# ----------------------------------------------------------------------------
# A. replay the workbook's own allocation, lot by lot
# ----------------------------------------------------------------------------
def test_a(fy, mrows, tx_fy, detail):
    head(f"A. {fy}: DOES EACH WORKBOOK SALE TAKE THE OLDEST AVAILABLE LOT?")
    wbs, st = wb_sale_rows(mrows)
    for k, v in st.items():
        say(f"{k}: {v}")
    state = build_state(mrows, tx_fy)
    stmt_sell = defaultdict(lambda: [0.0, 0.0])
    for e in tx_fy:
        if e["side"] == "sell" and e["gross"] is not None:
            stmt_sell[(e["sec"], e["date"])][0] += abs(e["qty"])
            stmt_sell[(e["sec"], e["date"])][1] += proc_net(e)
    groups = defaultdict(list)
    for s in wbs:
        groups[(s["sec"], s["sale_date"])].append(s)
    c, per_sec, first = Counter(), defaultdict(Counter), {}
    for (sec, sd), picks in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        c["sale groups (security + sale date)"] += 1
        lots = [l for l in state.get(sec, []) if l["date"] <= sd]
        by_id = {l["i"]: l for l in lots}
        taken, missing = defaultdict(float), 0
        for p in picks:
            cands = [l for l in lots if l["date"] == p["lot_date"] and l["rem"] - taken[l["i"]] > 1e-9]
            if not cands:
                missing += 1
                continue
            l = min(cands, key=lambda l: abs(l["unit"] - p["unit"]))
            if abs(l["unit"] - p["unit"]) > TOL_C * max(l["unit"], 1e-9):
                c["lot matched by date but unit cost differs >0.5% from rebuilt lot"] += 1
            taken[l["i"]] += min(p["sale_qty"], l["rem"] - taken[l["i"]])
        total = sum(taken.values())
        sq = stmt_sell.get((sec, sd))
        if sq is None:
            c["workbook sale on a day with no statement sell"] += 1
        elif abs(sq[0] - sum(p["sale_qty"] for p in picks)) > TOL_Q:
            c["workbook sale qty differs from statement sell qty that day"] += 1
        if missing or total <= TOL_Q:
            c["groups where a lot was NOT found in the rebuilt lots (date/qty)"] += 1
            per_sec[sec]["lot not found"] += 1
        else:
            fifo, need = defaultdict(float), total
            for l in sorted(lots, key=lambda l: (l["date"], l["i"])):
                if need <= 1e-9:
                    break
                if l["rem"] > 1e-9:
                    t = min(need, l["rem"])
                    fifo[l["i"]] += t
                    need -= t
            ids = set(taken) | set(fifo)
            per_sec[sec]["groups"] += 1
            if all(abs(taken.get(i, 0) - fifo.get(i, 0)) <= TOL_Q for i in ids):
                c["FIFO-consistent (same lots as oldest-first)"] += 1
                per_sec[sec]["same"] += 1
            else:
                w_cost, f_cost = wavg(taken, by_id, lambda l: l["unit"]), wavg(fifo, by_id, lambda l: l["unit"])
                w_day = wavg(taken, by_id, lambda l: l["date"].toordinal())
                f_day = wavg(fifo, by_id, lambda l: l["date"].toordinal())
                if w_day > f_day + 0.5:
                    kind = ("took NEWER lots, HIGHER cost" if w_cost > f_cost * (1 + TOL_C) else
                            "took NEWER lots, LOWER cost" if w_cost < f_cost * (1 - TOL_C) else
                            "took NEWER lots, same cost")
                else:
                    kind = "same-date lots, different pick"
                wl = sum(q for i, q in taken.items() if is_long(by_id[i]["date"], sd))
                fl = sum(q for i, q in fifo.items() if is_long(by_id[i]["date"], sd))
                lt = ("more LONG-term than FIFO" if wl > fl + TOL_Q else
                      "more SHORT-term than FIFO" if wl < fl - TOL_Q else "same long/short mix")
                unit_p = sq[1] / sq[0] if sq and sq[0] else None
                loss = "n/a"
                if unit_p is not None:
                    loss = f"FIFO pick {'loss' if f_cost > unit_p else 'gain'}, workbook pick {'loss' if w_cost > unit_p else 'gain'}"
                c["DIFFERS from oldest-first: " + kind] += 1
                c["~ of differing groups: " + lt] += 1
                c["~ of differing groups: " + loss] += 1
                per_sec[sec]["differs"] += 1
                if sec not in first:
                    first[sec] = (w_day - f_day, (w_cost / f_cost) if f_cost else 0.0, kind, lt)
                detail.append(dict(
                    security_id=sid(sec), sale_date=sd, sale_qty_matched=round(total, 3),
                    workbook_took=" | ".join(f"{by_id[i]['date']}:{q:g}@{by_id[i]['unit']:.4f}" for i, q in sorted(taken.items(), key=lambda kv: by_id[kv[0]]['date'])),
                    fifo_would_take=" | ".join(f"{by_id[i]['date']}:{q:g}@{by_id[i]['unit']:.4f}" for i, q in sorted(fifo.items(), key=lambda kv: by_id[kv[0]]['date'])),
                    category=kind, long_short=lt))
        for l in lots:                       # keep the state on the WORKBOOK's choices
            l["rem"] -= taken.get(l["i"], 0.0)
    n = c["sale groups (security + sale date)"]
    order = lambda k: 0 if k.startswith("sale") else 1 if k.startswith("FIFO") else 2 if k.startswith("DIFFERS") else 3 if k.startswith("~") else 4
    for k, v in sorted(c.items(), key=lambda kv: (order(kv[0]), kv[0])):
        say(f"{k}: {v}" + (f"  ({pct(v, n)} of groups)" if k.startswith(("FIFO", "DIFFERS", "groups where")) else ""))
    diff_secs = [s for s, v in per_sec.items() if v["differs"]]
    say(f"Securities with at least one differing sale: {len(diff_secs)} of {len(per_sec)}")
    say("Per security (differing ones): groups / differing / FIRST differing sale = lot age gap in days, "
        "unit-cost ratio workbook-vs-FIFO, kind")
    for s in sorted(diff_secs, key=lambda s: -per_sec[s]["differs"])[:40]:
        g, (dd, cr, kind, lt) = per_sec[s], first[s]
        say(f"   {sid(s)}: {g['groups']} / {g['differs']} / +{dd:.0f} days, x{cr:.2f}, {kind}, {lt}")
    return c, len(diff_secs), len(per_sec)


# ----------------------------------------------------------------------------
# B. which rule reproduces the workbook's gains?
# ----------------------------------------------------------------------------
RULES = {
    "FIFO (oldest first)": lambda a: min(a, key=lambda l: (l["date"], l["i"])),
    "LIFO (newest first)": lambda a: max(a, key=lambda l: (l["date"], l["i"])),
    "HIFO (highest cost first)": lambda a: max(a, key=lambda l: (l["unit"], -l["date"].toordinal())),
    "LOFO (lowest cost first)": lambda a: min(a, key=lambda l: (l["unit"], l["date"].toordinal())),
}


def run_alloc(events, opening, rule):
    lots, n = defaultdict(list), 0
    for o in opening:
        lots[o["sec"]].append(dict(i=n, date=o["date"] or SENTINEL, rem=o["qty"], unit=o["unit"]))
        n += 1
    res = defaultdict(lambda: {"ltcg": 0.0, "stcg": 0.0})
    over = set()
    for e in v2.order_events([x for x in events if x["side"] in ("buy", "sell")], True):
        q = abs(e["qty"])
        if q <= 0 or e["gross"] is None:
            continue
        if e["side"] == "buy":
            lots[e["sec"]].append(dict(i=n, date=e["date"], rem=q, unit=cost_net(e) / q))
            n += 1
            continue
        unit_p, need = proc_net(e) / q, q
        while need > 1e-9:
            avail = [l for l in lots[e["sec"]] if l["rem"] > 1e-9]
            if not avail:
                break
            l = RULES[rule](avail)
            t = min(need, l["rem"])
            res[e["sec"]]["ltcg" if is_long(l["date"], e["date"]) else "stcg"] += t * (unit_p - l["unit"])
            l["rem"] -= t
            need -= t
        if need > 1e-9:
            over.add(e["sec"])
    return res, over


def test_b(fy, mrows, tx_fy):
    head(f"B. {fy}: WHICH ALLOCATION RULE REPRODUCES THE WORKBOOK'S GAINS?")
    opening = [dict(sec=r["sec"], date=r.get("open_date"), qty=r["open_qty"], unit=r["open_cost"] / r["open_qty"])
               for r in mrows if r.get("open_qty") and r.get("open_cost")]
    wb, wq = defaultdict(lambda: {"l": 0.0, "s": 0.0}), defaultdict(float)
    for r in mrows:
        if r.get("sale_date") and r.get("sale_qty"):
            wb[r["sec"]]["l"] += r.get("ltcg") or 0.0
            wb[r["sec"]]["s"] += r.get("stcg") or 0.0
            wq[r["sec"]] += r["sale_qty"]
    sq = defaultdict(float)
    for e in tx_fy:
        if e["side"] == "sell":
            sq[e["sec"]] += abs(e["qty"])
    qty_ok = {s for s in wb if abs(wq[s] - sq.get(s, 0.0)) <= TOL_Q}
    say(f"Securities with workbook sales: {len(wb)}; sell quantity agrees with statements: {len(qty_ok)}")
    say("Match = per-security gain within 0.5% or Rs 1. 'clean' = quantity agrees AND the rule never oversells.")
    rows = []
    for name in RULES:
        res, over = run_alloc(tx_fy, opening, name)
        ct = cs = ctot = at = 0
        for s, v in wb.items():
            f = res.get(s, {"ltcg": 0.0, "stcg": 0.0})
            tot_ok = close(v["l"] + v["s"], f["ltcg"] + f["stcg"], 1.0, 0.005)
            spl_ok = tot_ok and close(v["l"], f["ltcg"], 1.0, 0.005) and close(v["s"], f["stcg"], 1.0, 0.005)
            at += tot_ok
            if s in qty_ok and s not in over:
                ctot += 1
                ct += tot_ok
                cs += spl_ok
        rows.append((ct, cs, ctot, at, len(wb), name, len(over)))
    w = v2.run_wac(tx_fy, [dict(o, date=o["date"] or SENTINEL) for o in opening], cost_net, proc_net)
    at = sum(1 for s, v in wb.items() if close(v["l"] + v["s"], w.get(s, 0.0), 1.0, 0.005))
    rows.append((-1, -1, -1, at, len(wb), "AVG (weighted average)", 0))
    for ct, cs, ctot, at, tot, name, nover in sorted(rows, key=lambda r: (-r[0], -r[3])):
        clean = f"clean total {ct}/{ctot}, clean LTCG+STCG split {cs}/{ctot}" if ctot >= 0 and ct >= 0 else "clean n/a"
        say(f"   {name:<28} {clean};  all securities total {at}/{tot};  oversold securities {nover}")
    best = max((r for r in rows if r[0] >= 0), key=lambda r: (r[0], r[3]))
    return f"{fy}: best rule {best[5]} (clean {best[0]}/{best[2]}, all {best[3]}/{best[4]})"


# ----------------------------------------------------------------------------
# C. next year's opening vs this year's closing
# ----------------------------------------------------------------------------
def qty_by_sec(rows, key):
    m = defaultdict(float)
    for r in rows:
        if r.get(key):
            m[r["sec"]] += r[key]
    return m


def test_c(fy, main_rows, tx):
    nxt = NEXT_FY.get(fy)
    if nxt not in main_rows or fy not in main_rows:
        return "n/a (next-year sheet missing)"
    head(f"C. {nxt} OPENING vs {fy} CLOSING: WHAT EXPLAINS THE BREAK?")
    cur, nx = main_rows[fy], main_rows[nxt]
    o, b, s = (qty_by_sec(cur, k) for k in ("open_qty", "buy_qty", "sale_qty"))
    closing = {k: o.get(k, 0) + b.get(k, 0) - s.get(k, 0) for k in set(o) | set(b) | set(s)}
    nopen = qty_by_sec(nx, "open_qty")
    nbuy = defaultdict(float)
    for e in dedup(tx):
        if e["fy"] == nxt and e["side"] == "buy":
            nbuy[e["sec"]] += abs(e["qty"])
    eq = lambda a, c_: abs(a - c_) <= TOL_Q
    buckets = defaultdict(list)
    for k in set(closing) | set(nopen):
        cl, no = closing.get(k, 0.0), nopen.get(k, 0.0)
        if cl <= TOL_Q and no <= TOL_Q:
            continue
        if eq(cl, no):
            tag = "equal (roll-forward holds)"
        elif cl > TOL_Q and eq(no, 2 * cl):
            tag = "next opening = DOUBLE the closing"
        elif eq(no, cl + nbuy.get(k, 0.0)) and nbuy.get(k, 0.0) > TOL_Q:
            tag = f"next opening = closing + statement buys of {nxt}"
        elif eq(no, o.get(k, 0.0)) and o.get(k, 0.0) > TOL_Q:
            tag = f"next opening = {fy} OPENING copied unchanged"
        elif no <= TOL_Q:
            tag = "closing > 0 but next opening is zero/absent"
        elif cl <= TOL_Q:
            tag = "closing is zero but next opening > 0"
        elif no > cl:
            tag = "next opening LARGER, no simple pattern"
        else:
            tag = "next opening SMALLER, no simple pattern"
        buckets[tag].append(sid(k))
    tot = sum(len(v) for v in buckets.values())
    say(f"Securities compared: {tot}")
    for tag, ids in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
        say(f"   {len(ids):>3} x {tag}: {', '.join(sorted(ids)[:15])}{' ...' if len(ids) > 15 else ''}")
    # lot level
    rem = []
    for r in cur:
        lot = row_lot(r)
        if lot:
            left = lot[2] - (r.get("sale_qty") or 0.0)
            if left > TOL_Q:
                rem.append((r["sec"], lot[1], left))
    lc, ls = Counter(), {(k, d) for k, d, _ in rem}
    ss = {k for k, _, _ in rem}
    n_open = 0
    for r in nx:
        if r.get("open_qty"):
            n_open += 1
            d = r.get("open_date") or SENTINEL
            if any(k == r["sec"] and dd == d and eq(q, r["open_qty"]) for k, dd, q in rem):
                lc["same security + date + quantity as an unsold remainder"] += 1
            elif (r["sec"], d) in ls:
                lc["same security + date, DIFFERENT quantity"] += 1
            elif r["sec"] in ss:
                lc["same security only (date not found)"] += 1
            else:
                lc["security has no unsold remainder"] += 1
    say(f"Lot level: {n_open} opening lots in {nxt} vs {len(rem)} unsold remainders in {fy} (row level)")
    for k, v in lc.most_common():
        say(f"   {v:>4} ({pct(v, n_open)})  {k}")
    return f"{fy}->{nxt}: " + "; ".join(f"{len(v)} {t}" for t, v in sorted(buckets.items(), key=lambda kv: -len(kv[1]))[:4])


# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--fy", default="25-26", choices=["24-25", "25-26"])
    ap.add_argument("--out", default="./probe_out_v3")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    v2.MODE["brk"] = "per_unit"

    wb = openpyxl.load_workbook(a.file, data_only=True)
    dq_tx, dq_main = defaultdict(Counter), defaultdict(Counter)
    tx = v2.load_tx(wb, dq_tx)
    for e in tx:
        e["side"] = v2.classify(e)
        e["secid"] = sid(e["sec"])
    main_rows = v2.load_main(wb, dq_main)
    for rs in main_rows.values():
        for r in rs:
            r["secid"] = sid(r["sec"])
    if a.fy not in main_rows or not main_rows[a.fy]:
        sys.exit(f"No Main sheet rows found for {a.fy}; check sheet names in pms_rules_probe_v2.py config.")
    raw_fy = [e for e in tx if e["fy"] == a.fy]
    tx_fy = dedup(raw_fy)
    head(f"SETUP ({a.fy})")
    say(f"Statement rows: {len(raw_fy)}; exact duplicates removed: {len(raw_fy) - len(tx_fy)} (rule I5: workbook seems to count them once)")
    say("Cost = Settlement Amount - STT on buys; proceeds = Settlement Amount + STT on sells (rule CH3).")
    say("Corporate-action rows (buyback, bonus, dividend reinvest, security out) are excluded from lot matching.")

    detail = []
    c, nd, ns = test_a(a.fy, main_rows[a.fy], tx_fy, detail)
    rb = test_b(a.fy, main_rows[a.fy], tx_fy)
    rc = test_c(a.fy, main_rows, tx)

    head("ANSWER SHEET: paste this section back")
    n = c["sale groups (security + sale date)"]
    cons = c["FIFO-consistent (same lots as oldest-first)"]
    say(f"A  sale groups tested                : {n}")
    say(f"A  FIFO-consistent                   : {cons} ({pct(cons, n)})")
    say(f"A  differing from oldest-first       : {sum(v for k, v in c.items() if k.startswith('DIFFERS'))} "
        f"in {nd} of {ns} securities")
    for k, v in c.items():
        if k.startswith("DIFFERS"):
            say(f"A    {k.replace('DIFFERS from oldest-first: ', '')}: {v}")
    say(f"B  {rb}")
    say(f"C  {rc}")

    with open(os.path.join(a.out, "probe_results_v3.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(v2.OUT))
    if detail:
        p = os.path.join(a.out, f"fy{a.fy}_allocation_detail_LOCAL_ONLY.csv")
        with open(p, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(detail[0]))
            w.writeheader()
            w.writerows(detail)
    with open(os.path.join(a.out, "security_id_map.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "normalised_name (LOCAL ONLY - DO NOT SHARE)"])
        for nme, i in v2.SEC_IDS.items():
            w.writerow([i, nme])
    say("")
    say(f"Saved probe_results_v3.txt (shareable after your review); the *_LOCAL_ONLY.csv and "
        f"security_id_map.csv stay private, in {a.out}")


if __name__ == "__main__":
    main()
