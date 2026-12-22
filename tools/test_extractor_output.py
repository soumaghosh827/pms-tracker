#!/usr/bin/env python3
"""
Verify extractor output (Excel) against the source PDF.

Setup:  pip install pdfplumber pandas openpyxl numpy
Usage:  python verify_pms.py statement.pdf out/motilal/transactions.xlsx
        python verify_pms.py statement.pdf transactions.xlsx --pages 1-3 --margins 40,30 \
            --rule "Quantity * Rate = Amount" --report out/verify.xlsx

Check 1  PDF <-> Excel   Every number is read from the PDF independently (raw words, no table
                         logic) and compared page by page with the Excel numbers (needs the
                         'page' column the extractor writes). Reports numbers missing from
                         Excel, numbers in Excel that are not on that PDF page, and sign flips.
Check 2  Arithmetic      Row relations (A * B = C, A + B = C, running balance) are discovered
                         automatically and violations reported. Your own rules via --rule.
Check 3  Totals          'Total' rows (or the Day Total column) are re-added from the rows
                         above them.

Check 4  Layout          Numbers of one Excel row must sit on one PDF line, and each numeric cell must
                         sit at its column's x-position: catches mixed-up rows and wrong/swapped columns
                         that Check 1 cannot see (the same numbers are still on the page).

Exit code is 1 when any HIGH severity finding exists (usable in a regression runner).
"""
import argparse
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from difflib import get_close_matches
from pathlib import Path

import numpy as np
import pandas as pd
import pdfplumber
from statistics import median

try:  # reuse the extractor's short keys/folders: python verify_pms.py motilal
    from extractor import PDFS, PMS_DIR
except ImportError:
    try:
        from extractor import PDFS, PMS_DIR
    except ImportError:
        PDFS, PMS_DIR = {}, Path(".")

NUM_RE = re.compile(r"\(?[-+]?(?:\d[\d,]*\.?\d*|\.\d+)\)?[-%]?")
PAGE_RE = re.compile(r"page\s*\d+\s*(of|/)\s*\d+", re.I)
TOTAL_RE = re.compile(r"^\s*(?:grand\s+|sub\s*)?total\b|\btotal\b.*\bamount\b", re.I)
MIN_ROWS = 5


# ----------------------------------------------------------------------------- parsing
def parse_num(tok):
    """'1,234.50' -> 1234.50; '(123.00)', '-123', '123-' -> negative; anything else -> None."""
    t = str(tok).strip()
    if not NUM_RE.fullmatch(t):
        return None
    core = re.sub(r"[()+\-%,]", "", t)
    try:
        d = Decimal(core)
    except InvalidOperation:
        return None
    return -d if (t.startswith(("(", "-")) or t.endswith("-")) else d


def has_sep(tok):
    return "." in tok or "," in tok


def is_num(x):
    return isinstance(x, (int, float, np.integer, np.floating)) and not isinstance(x, (bool, np.bool_))


def dec(x):
    return Decimal(repr(round(float(x), 6)))


def parse_pages(spec, total):
    if not spec:
        return list(range(total))
    pages = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        pages.update(range(int(a) - 1, int(b or a)))
    return sorted(p for p in pages if 0 <= p < total)


# ----------------------------------------------------------------------------- readers
def split_tokens(text):
    """[(raw, value, glued)] for one PDF word. The extractor splits words that run across column
    edges, so '123.00456.00' is read as two numbers here too (2-decimal heuristic; glued=True: x unreliable)."""
    v = parse_num(text)
    if v is not None:
        return [(text, v, False)]
    if text.count(".") >= 2:
        parts = re.findall(r"\(?-?\d[\d,]*\.\d{2}\)?", text)
        return [(p, parse_num(p), True) for p in parts if parse_num(p) is not None]
    return []


def pdf_tokens(pdf, idxs, margins):
    """page number -> [(Decimal, raw, line text, line no, x0, x1)] in reading order, from raw words."""
    top_m, bot_m = margins
    out = {}
    for i in idxs:
        page = pdf.pages[i]
        words = page.extract_words(x_tolerance=1.5, y_tolerance=2)
        words = [w for w in words if w["top"] >= top_m and w["bottom"] <= page.height - bot_m]
        words.sort(key=lambda w: (w["top"], w["x0"]))
        lines, ltop = [], None
        for w in words:
            if ltop is None or w["top"] - ltop > 3:
                lines.append([])
                ltop = w["top"]
            lines[-1].append(w)
        toks = []
        for li, ln in enumerate(lines):
            ln.sort(key=lambda w: w["x0"])
            text = " ".join(w["text"] for w in ln)
            if PAGE_RE.search(text):
                continue
            for w in ln:
                for raw, v, glued in split_tokens(w["text"]):
                    toks.append((v, raw, text[:140], li, None if glued else w["x0"], None if glued else w["x1"]))
        out[i + 1] = toks
    return out


def excel_tokens(sheets):
    """page number -> [(Decimal, raw, sheet, excel row, column)]. Text cells are split on
    whitespace so '05 Dec 2025' yields the same tokens as the PDF words."""
    out = defaultdict(list)
    for sname, df in sheets.items():
        cols = list(df.columns)
        pi = cols.index("page") if "page" in cols else None
        vals = df.to_numpy(dtype=object)
        for r in range(len(vals)):
            pg = 0
            if pi is not None and is_num(vals[r][pi]) and vals[r][pi] == vals[r][pi]:
                pg = int(vals[r][pi])
            for ci, col in enumerate(cols):
                cell = vals[r][ci]
                if ci == pi or cell is None or (isinstance(cell, float) and cell != cell):
                    continue
                if is_num(cell):
                    out[pg].append((dec(cell), str(cell), sname, r + 2, col, True))
                elif isinstance(cell, str):
                    for t in cell.split():
                        v = parse_num(t)
                        if v is not None:
                            out[pg].append((v, t, sname, r + 2, col, False))
    return out


# ----------------------------------------------------------------------------- check 1
def f(v):
    return float(v)


def nearest(tok, pool):
    """Raw text of the token in pool whose digits most resemble tok (ignores commas/zeros/sign)."""
    norm = lambda t: format(abs(t[0]).normalize(), "f")
    hit = get_close_matches(norm(tok), [norm(q) for q in pool], n=1, cutoff=0.7)
    return next((q[1] for q in pool if norm(q) == hit[0]), None) if hit else None


def compare(pdf_by_page, xl_by_page, drop_totals=False):
    recs, pdf_pages_of = [], defaultdict(set)
    for p, toks in pdf_by_page.items():
        for t in toks:
            pdf_pages_of[t[0]].add(p)

    def rec(page, issue, sev, pdf=None, xl=None, note=""):
        recs.append({
            "page": page, "severity": sev, "issue": issue,
            "pdf_value": pdf[1] if pdf else "", "pdf_line": pdf[2] if pdf else "",
            "excel_value": xl[1] if xl else "",
            "sheet": xl[2] if xl else "", "excel_row": xl[3] if xl else "",
            "column": xl[4] if xl else "", "note": note,
        })

    for p in sorted(set(pdf_by_page) | set(xl_by_page)):
        P, X = pdf_by_page.get(p), xl_by_page.get(p, [])
        if P is None:
            rec(p, "Excel rows reference a page not checked/not in PDF", "HIGH", note=f"{len(X)} numbers")
            continue
        if not X:
            if P:
                rec(p, "Page has numbers but no Excel rows", "HIGH", note=f"{len(P)} numbers on page")
            continue
        left = Counter(t[0] for t in X)
        pdf_only = []
        for t in P:
            if left[t[0]] > 0:
                left[t[0]] -= 1
            else:
                pdf_only.append(t)
        left = Counter(t[0] for t in P)
        xl_only = []
        for t in X:
            if left[t[0]] > 0:
                left[t[0]] -= 1
            else:
                xl_only.append(t)
        # sign flips: same magnitude, opposite sign
        for x in list(xl_only):
            m = next((q for q in pdf_only if q[0] == -x[0] and x[0] != 0), None)
            if m:
                pdf_only.remove(m)
                xl_only.remove(x)
                rec(p, "Sign differs", "HIGH", m, x, f"PDF {m[1]} vs Excel {x[1]}")
        for x in xl_only:
            near = nearest(x, pdf_only)
            other = sorted(pdf_pages_of.get(x[0], ()))
            note = f"closest PDF-only token on page: {near}" if near else ""
            if other:
                note += f"{' | ' if note else ''}value exists on PDF page(s) {other} (wrong page?)"
            rec(p, "In Excel, not on this PDF page", "HIGH", None, x, note)
        for q in pdf_only:
            near = nearest(q, xl_only)
            plain = not has_sep(q[1])
            tot = drop_totals and bool(TOTAL_RE.search(q[2]))  # --day-totals deletes total rows
            note = f"closest Excel-only value: {near}" if near else ""
            if plain or tot:
                why = "total row (removed by --day-totals)" if tot else "plain integer, likely serial/page/ID noise"
                note += f"{' | ' if note else ''}{why}"
            rec(p, "In PDF, not in Excel", "LOW" if (plain or tot) else "HIGH", q, None, note)
    return recs


# ----------------------------------------------------------------------------- check 4
def mk_rec(page, issue, sev, pdf=None, xl=None, note=""):
    return {"page": page, "severity": sev, "issue": issue,
            "pdf_value": pdf[1] if pdf else "", "pdf_line": pdf[2] if pdf else "",
            "excel_value": xl[1] if xl else "", "sheet": xl[2] if xl else "",
            "excel_row": xl[3] if xl else "", "column": xl[4] if xl else "", "note": note}


def check_layout(pdf_by_page, xl_by_page, row_lines, col_tol):
    """(a) All numbers of one Excel row must sit on one PDF line (or within `row_lines`
    neighbouring lines for wrapped rows): catches rows that mix values of different rows.
    (b) A numeric cell must sit at the x-position of the rest of its column on that page
    (left edge, right edge or centre within col_tol pt): catches values that landed in the
    wrong column or were swapped between cells."""
    recs, cells = [], []
    for p, X in xl_by_page.items():
        P = pdf_by_page.get(p)
        if not P:
            continue
        nl = max(t[3] for t in P) + 1
        lines = [[] for _ in range(nl)]
        for t in P:
            lines[t[3]].append(t)
        wins = []  # (width, value counter, tokens) for every run of 1..row_lines lines
        for s in range(nl):
            for w in range(1, row_lines + 1):
                if s + w <= nl:
                    toks = [t for ln in lines[s:s + w] for t in ln]
                    wins.append((w, Counter(t[0] for t in toks), toks))
        page_c = Counter(t[0] for t in P)
        rows = defaultdict(list)
        for x in X:
            if x[4] != "Day Total":
                rows[(x[2], x[3])].append(x)
        for (sheet, r), xs in rows.items():
            R = Counter(x[0] for x in xs)
            if len(xs) < 2 or R - page_c:
                continue  # a single value, or a value missing from the page (Check 1 reports it)
            ok = [w for w in wins if not (R - w[1])]
            if not ok:
                best = max(wins, key=lambda w: sum((R & w[1]).values()))
                txt = " / ".join(dict.fromkeys(t[2] for t in best[2]))[:200]
                recs.append(mk_rec(p, "Row numbers not on one PDF line", "HIGH", (None, "", txt),
                                   (None, " ".join(x[1] for x in xs), sheet, r, "(row)"),
                                   "values exist on the page but not together: mixed-up rows/columns?"))
                continue
            toks = min(ok, key=lambda w: w[0])[2]
            for x in xs:
                if x[5]:  # numeric cells only; text-cell tokens have no fixed column position
                    pos = [(t[4], t[5], t[2]) for t in toks if t[0] == x[0] and t[4] is not None]
                    if pos:
                        cells.append((p, x, pos))
    groups = defaultdict(list)
    for c in cells:
        groups[(c[0], c[1][2], c[1][4])].append(c)
    for (p, sheet, col), cs in groups.items():
        if len(cs) < 4:
            continue
        for i, (_, x, pos) in enumerate(cs):
            peers = [q for j, c in enumerate(cs) if j != i for q in c[2]]
            dev, line = min((min(abs(a - a2), abs(b - b2), abs((a + b) / 2 - (a2 + b2) / 2)), txt)
                            for a, b, txt in pos for a2, b2, _ in peers)
            if dev > col_tol:
                recs.append(mk_rec(p, "Cell sits at another column's position on the PDF", "HIGH",
                                   (None, "", line), x, f"{dev:.0f}pt from the nearest other '{col}' cell on this page"))
    return recs


# ----------------------------------------------------------------------------- numeric frame
def to_num(x):
    if x is None or isinstance(x, (bool, np.bool_)):
        return np.nan
    if is_num(x):
        return float(x)
    v = parse_num(x)
    return float(v) if v is not None else np.nan


def numeric_frame(df):
    return df.drop(columns=["page"], errors="ignore").apply(lambda s: s.map(to_num)).astype(float)


def page_of(df, i):
    return df.at[i, "page"] if "page" in df.columns else ""


def close(a, b, abs_tol, rel_tol, extra=0.0):
    return abs(a - b) <= max(abs_tol, rel_tol * abs(b)) + extra


# ----------------------------------------------------------------------------- check 2
def arith_violation(df, sheet, i, rel, lhs, rhs, extra=""):
    return {"sheet": sheet, "excel_row": i + 2, "page": page_of(df, i), "relation": rel,
            "computed": round(float(lhs), 6), "in_excel": round(float(rhs), 6),
            "difference": round(float(lhs - rhs), 6), "note": extra}


def check_arithmetic(df, num, sheet, a):
    out, found = [], []
    cols = [c for c in num.columns if num[c].notna().sum() >= MIN_ROWS and num[c].nunique() >= 3]
    A = {c: num[c].to_numpy() for c in cols}
    loose = lambda l, r: np.abs(l - r) <= np.maximum(5 * a.abs_tol, 0.01 * np.abs(r))
    strict = lambda l, r: np.abs(l - r) <= np.maximum(a.abs_tol, a.rel_tol * np.abs(r))

    def residual_col(d, bad):
        """Column whose |value| matches the gap |d| on most of the failing rows."""
        best, frac = None, 0.0
        for cz in cols:
            z = np.abs(np.nan_to_num(A[cz]))
            f = (bad & strict(np.abs(np.nan_to_num(d)), z)).sum() / bad.sum()
            if f > frac:
                best, frac = cz, f
        return best if frac >= a.min_support else None

    def test(rel, l, r, mask):
        if mask.sum() < MIN_ROWS or loose(l[mask], r[mask]).mean() < a.min_support:
            return
        found.append(rel)
        bad = mask & ~strict(np.nan_to_num(l), np.nan_to_num(r))
        if bad.any():
            cz = residual_col(l - r, bad)
            if cz is not None:
                found[-1] = f"{rel}  (gap explained by {cz})"
                explained = strict(np.abs(np.nan_to_num(l - r)), np.abs(np.nan_to_num(A[cz])))
                bad = bad & ~explained
        if bad.sum() > (1 - a.min_support) * mask.sum():
            found[-1] = f"{found[-1]}  (approximate only, not an exact identity: not enforced)"
            return
        for pos in np.flatnonzero(bad):
            out.append(arith_violation(df, sheet, num.index[pos], rel, l[pos], r[pos]))

    with np.errstate(invalid="ignore"):
        for x in range(len(cols)):
            for y in range(x + 1, len(cols)):
                cx, cy = cols[x], cols[y]
                for ck in cols:
                    if ck in (cx, cy):
                        continue
                    base = ~np.isnan(A[cx]) & ~np.isnan(A[cy]) & ~np.isnan(A[ck]) & (A[cx] != 0) & (A[cy] != 0)
                    test(f"|{cx} * {cy}| = |{ck}|", np.abs(A[cx] * A[cy]), np.abs(A[ck]), base)
                    test(f"{cx} + {cy} = {ck}", A[cx] + A[cy], A[ck], base)
        for cb in cols:  # running balance: balance[i] - balance[i-1] = +/- amount[i]
            d = num[cb].diff().to_numpy()
            for ca in cols:
                if ca == cb:
                    continue
                m = ~np.isnan(d) & ~np.isnan(A[ca]) & (A[ca] != 0)
                if m.sum() < MIN_ROWS:
                    continue
                plus = loose(d[m], A[ca][m]).mean() >= loose(d[m], -A[ca][m]).mean()
                amt = A[ca] if plus else -A[ca]
                test(f"{cb}[i] - {cb}[i-1] = {'+' if plus else '-'}{ca}[i]", d, amt, m)
    for rule in a.rule or []:
        lhs, _, rhs = rule.partition("=")
        try:
            l = num.eval(lhs.strip(), engine="python").to_numpy(float)
            r = num.eval(rhs.strip(), engine="python").to_numpy(float)
        except Exception as e:
            sys.exit(f"Bad --rule {rule!r}: {e} (wrap names with spaces in backticks)")
        m = ~np.isnan(l) & ~np.isnan(r)
        found.append(rule + "  [user rule]")
        for pos in np.flatnonzero(m & ~strict(np.nan_to_num(l), np.nan_to_num(r))):
            out.append(arith_violation(df, sheet, num.index[pos], rule, l[pos], r[pos], "user rule"))
    return out, found


# ----------------------------------------------------------------------------- check 3
def check_totals(df, num, sheet, a):
    out, stats = [], []
    lab = df.drop(columns=["page"], errors="ignore").iloc[:, :3].fillna("").astype(str).agg(" ".join, axis=1)
    tot = lab.str.contains(TOTAL_RE) & num.notna().any(axis=1)
    cols = [c for c in num.columns if c != "Day Total"]
    events, block, rows_all, prev = [], [], [], []
    for i in df.index:
        if tot[i]:
            for c in cols:
                v = num.at[i, c]
                if np.isnan(v):
                    continue
                cand = {"rows since last total": num.loc[block, c].sum(),
                        "rows since last total (abs)": num.loc[block, c].abs().sum(),
                        "all rows above": num.loc[rows_all, c].sum(),
                        "all rows above (abs)": num.loc[rows_all, c].abs().sum(),
                        "earlier total rows": num.loc[prev, c].sum()}
                ok = [k for k, s in cand.items() if close(s, v, a.abs_tol, a.rel_tol, 0.005 * len(block))]
                events.append((i, c, v, ok, cand))
            prev.append(i)
            block = []
        else:
            block.append(i)
            rows_all.append(i)
    by_col = defaultdict(list)
    for e in events:
        by_col[e[1]].append(bool(e[3]))
    summable = {c for c, r in by_col.items() if sum(r) / len(r) >= 0.5}
    row_ok = defaultdict(bool)
    for i, c, v, ok, _ in events:
        row_ok[i] |= bool(ok)
    for i, c, v, ok, cand in events:
        if ok or not (c in summable or not row_ok[i]):
            continue
        k, s = min(cand.items(), key=lambda kv: abs(kv[1] - v))
        out.append({"sheet": sheet, "excel_row": i + 2, "page": page_of(df, i), "column": c,
                    "total_in_excel": v, "recomputed": round(float(s), 6), "basis": k,
                    "difference": round(float(v - s), 6), "label": lab[i][:60]})
    stats.append(f"{len(events)} total-row values tested, {sum(1 for e in events if e[3])} matched")

    dcol = next((c for c in num.columns if c.strip().lower() == "day total"), None)
    if dcol:
        start, n_tested = 0, 0
        marks = list(num.index[num[dcol].notna()])
        for i in marks:
            blk = [j for j in num.index if start <= j <= i and not tot[j]]
            start = i + 1
            v = num.at[i, dcol]
            n_tested += 1
            hit = False
            for c in cols:
                s = num.loc[blk, c].sum()
                if any(close(x, v, a.abs_tol, a.rel_tol, 0.005 * len(blk)) for x in (s, num.loc[blk, c].abs().sum())):
                    hit = True
                    break
            if not hit:
                best = min((abs(num.loc[blk, c].sum() - v), c, num.loc[blk, c].sum()) for c in cols)
                out.append({"sheet": sheet, "excel_row": i + 2, "page": page_of(df, i), "column": dcol,
                            "total_in_excel": v, "recomputed": round(float(best[2]), 6),
                            "basis": f"closest column sum: {best[1]}", "difference": round(float(v - best[2]), 6),
                            "label": f"{len(blk)} rows in day block"})
        stats.append(f"{n_tested} Day Total values tested")
    return out, stats


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Verify extractor Excel output against the source PDF")
    ap.add_argument("pdf", help="PDF path, or an extractor short key (" + ", ".join(PDFS) + ")")
    ap.add_argument("xlsx", nargs="?",
                    help="Excel written by the extractor (all sheets checked). Default: <out>/<key or pdf name>/transactions.xlsx")
    ap.add_argument("--out", default="out", help="the extractor's --out folder (used for the default xlsx path)")
    ap.add_argument("--pages", help="e.g. 1-3,5 (1-based). Default: all")
    ap.add_argument("--sheets", help="comma-separated sheet names to check. Default: all")
    ap.add_argument("--password", help="password for protected PDFs")
    ap.add_argument("--margins", default="0,0", help="TOP,BOTTOM points to ignore on every page (headers/footers)")
    ap.add_argument("--rule", action="append",
                    help="extra row rule, e.g. \"Quantity * Rate = Amount\" (use `backticks` around names with spaces)")
    ap.add_argument("--abs-tol", type=float, default=0.05)
    ap.add_argument("--rel-tol", type=float, default=0.0005)
    ap.add_argument("--min-support", type=float, default=0.9,
                    help="share of rows that must satisfy a relation before it is treated as real")
    ap.add_argument("--no-arith", action="store_true", help="skip checks 2 and 3")
    ap.add_argument("--no-layout", action="store_true", help="skip check 4 (row/column layout)")
    ap.add_argument("--row-lines", type=int, default=3,
                    help="max PDF lines one Excel row may span (wrapped rows)")
    ap.add_argument("--col-tol", type=float, default=15.0,
                    help="points a number may sit away from its column's x-position")
    ap.add_argument("--report", help="report path (default: <xlsx folder>/verification_report.xlsx)")
    a = ap.parse_args()
    key = a.pdf if a.pdf in PDFS else Path(a.pdf).stem
    if a.pdf in PDFS:
        a.pdf = str(PMS_DIR / PDFS[a.pdf])
    a.xlsx = a.xlsx or str(Path(a.out) / key / "transactions.xlsx")
    print(f"PDF: {a.pdf}\nExcel: {a.xlsx}")

    top_m, bot_m = (float(x) for x in a.margins.split(","))
    sheets = pd.read_excel(a.xlsx, sheet_name=None, dtype=object)
    if a.sheets:
        keep = {s.strip() for s in a.sheets.split(",")}
        sheets = {k: v for k, v in sheets.items() if k in keep}
    if not sheets:
        sys.exit("No matching sheets in the Excel file.")
    if not any("page" in df.columns for df in sheets.values()):
        print("WARNING: no 'page' column - comparison falls back to the whole document (page 0).")

    with pdfplumber.open(a.pdf, password=a.password) as pdf:
        idxs = parse_pages(a.pages, len(pdf.pages))
        pdf_by_page = pdf_tokens(pdf, idxs, (top_m, bot_m))
    xl_by_page = excel_tokens(sheets)
    if 0 in xl_by_page:  # no page column: merge everything onto one pseudo page
        merged = [t for toks in pdf_by_page.values() for t in toks]
        pdf_by_page = {0: merged}
    elif a.pages:
        wanted = {i + 1 for i in idxs}
        xl_by_page = {p: t for p, t in xl_by_page.items() if p in wanted}

    cmp_recs = compare(pdf_by_page, xl_by_page, any("Day Total" in df.columns for df in sheets.values()))
    if not a.no_layout and 0 not in xl_by_page:
        cmp_recs += check_layout(pdf_by_page, xl_by_page, a.row_lines, a.col_tol)
    arith, found, totals, tstats = [], [], [], []
    if not a.no_arith:
        for sname, df in sheets.items():
            num = numeric_frame(df)
            v, fnd = check_arithmetic(df, num, sname, a)
            arith += v
            found += [f"{sname}: {x}" for x in fnd]
            t, st = check_totals(df, num, sname, a)
            totals += t
            tstats += [f"{sname}: {x}" for x in st]

    # ---- console summary
    n_pdf = sum(len(t) for t in pdf_by_page.values())
    n_xl = sum(len(t) for t in xl_by_page.values())
    high = [r for r in cmp_recs if r["severity"] == "HIGH"]
    low = [r for r in cmp_recs if r["severity"] == "LOW"]
    print(f"\nPDF numbers read: {n_pdf} | Excel numbers: {n_xl}")
    print(f"CHECK 1+4 PDF vs Excel, row/column layout : {len(high)} HIGH, {len(low)} LOW findings")
    for r in high[:25]:
        where = f"{r['sheet']}!row {r['excel_row']} [{r['column']}]" if r["sheet"] else "-"
        print(f"  p{r['page']:<3} {r['issue']:<34} pdf={r['pdf_value'] or '-':<14} excel={r['excel_value'] or '-':<14} {where}")
        if r["note"]:
            print(f"        {r['note']}")
    if len(high) > 25:
        print(f"  ... {len(high) - 25} more in the report")
    if not a.no_arith:
        print(f"CHECK 2  Arithmetic   : {len(arith)} violations; relations in force:")
        for x in found or ["(none discovered - use --rule)"]:
            print(f"  - {x}")
        for v in arith[:15]:
            print(f"  {v['sheet']}!row {v['excel_row']} p{v['page']}: {v['relation']}  computed={v['computed']} excel={v['in_excel']} diff={v['difference']}")
        print(f"CHECK 3  Totals       : {len(totals)} mismatches ({'; '.join(tstats) or 'no total rows found'})")
        for t in totals[:15]:
            print(f"  {t['sheet']}!row {t['excel_row']} p{t['page']} [{t['column']}]: excel={t['total_in_excel']} recomputed={t['recomputed']} diff={t['difference']} ({t['basis']})")

    # ---- Excel report
    rp = Path(a.report) if a.report else Path(a.xlsx).with_name("verification_report.xlsx")
    summary = pd.DataFrame({
        "check": ["PDF vs Excel (HIGH)", "PDF vs Excel (LOW)", "Arithmetic violations", "Total mismatches"],
        "findings": [len(high), len(low), len(arith), len(totals)],
    })
    with pd.ExcelWriter(rp, engine="openpyxl") as xl:
        summary.to_excel(xl, sheet_name="Summary", index=False)
        pd.DataFrame(cmp_recs).to_excel(xl, sheet_name="PDF_vs_Excel", index=False)
        pd.DataFrame(arith).to_excel(xl, sheet_name="Arithmetic", index=False)
        pd.DataFrame(totals).to_excel(xl, sheet_name="Totals", index=False)
        pd.DataFrame({"relations_in_force": found}).to_excel(xl, sheet_name="Relations", index=False)
        for ws in xl.book.worksheets:
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(
                    max(len(str(c.value)) if c.value is not None else 0 for c in col) + 2, 60)
    print(f"\nReport: {rp.resolve()}")
    sys.exit(1 if (high or arith or totals) else 0)


if __name__ == "__main__":
    main()
