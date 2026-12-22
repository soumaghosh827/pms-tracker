#!/usr/bin/env python3
"""
Extract transaction tables from a PMS PDF and visually verify detection.

Setup:  pip install pdfplumber pandas openpyxl
Usage:  python extract_pms_pdf.py report.pdf
        python extract_pms_pdf.py report.pdf --pages 1-3 --strategy text --out out

Outputs (in --out, default ./pdf_out):
  transactions.csv / transactions.xlsx   combined table
  debug_page_<n>.png                     page image with detected lines/cells overlaid
"""
import argparse
import re
import sys
from bisect import bisect_right
from pathlib import Path
from statistics import median

import pandas as pd
import pdfplumber

PMS_DIR = Path("./PMS")
PDFS = {
    "360": "360One_W02047_103882_TransactionStatement_India94CT.pdf",
    "sbi": "102357_SBIAeonAlpha_TransactionStatement_India94Ca.pdf",
    "unifi": "Unifi_R16_17963_TransactionStatement_India94OT.pdf",
    "motilal": "Motilal_Oswal_Transaction Statement - FOP2368.pdf",
    "buoyant": "Buoyant_whole_report.pdf",
    "incred": "Incred_R22_100842_TransactionStatement_India94CT (3).pdf",
    "dynamic": "Z975_26616_TransactionStatement_India94OT.pdf",
    "icici": "ICICI_PrimeZ1098_43923_TransactionStatement_India94OT.pdf",
}

SETTINGS = {
    # Use when the PDF has ruled/bordered tables
    "lines": {"vertical_strategy": "lines", "horizontal_strategy": "lines"},
    # Use for borderless, whitespace-aligned tables
    "text": {
        "vertical_strategy": "text",
        "horizontal_strategy": "text",
        "snap_tolerance": 3,
        "join_tolerance": 3,
        "intersection_tolerance": 5,
    },
}


def parse_pages(spec, total):
    if not spec:
        return list(range(total))
    pages = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        pages.update(range(int(a) - 1, int(b or a)))
    return sorted(p for p in pages if 0 <= p < total)


def clean(cell):
    if cell is None:
        return ""
    return re.sub(r"\s+", " ", str(cell)).strip()


def normalize(t):
    """Clean cells; keep ONE blank row where a gap exists (header grouping needs it)."""
    out = []
    for r in ([clean(c) for c in r] for r in t):
        if any(r) or (out and any(out[-1])):
            out.append(r)
    while out and not any(out[-1]):
        out.pop()
    return out


def is_degenerate(t):
    """True when data rows only have content in column 0 (columns not split)."""
    filled = [r for r in t[1:] if any(r)]
    if not filled:
        return False
    only_first = sum(1 for r in filled if r[0] and not any(r[1:]))
    return only_first / len(filled) > 0.8


OPTS = {"motilal": False}


def motilal_group(rows, tops, hdr_bottom):
    """Motilal only. Lines above the header's bottom edge = header (joined per column).
    Every other line is attached to the nearest record line (serial no. or 'Total') by vertical position."""
    serial = lambda r: bool(re.fullmatch(r"\d+", r[0].strip()))
    f = next((i for i, r in enumerate(rows) if serial(r)), None)
    if not f:
        return rows
    s = next((i for i in range(f) if rows[i][0].strip().lower().startswith("sr")), 0)
    h_end = f
    for i in range(s, f):
        if any(rows[i]) and sum(1 for c in rows[i] if c) < 3:
            h_end = i
            break
    print([(i, tops[i], rows[i]) for i in range(s, f + 1)])
    hdr = [i for i in range(s, h_end) if any(rows[i])]
    body = [i for i in range(h_end, len(rows)) if any(rows[i])]
    anchors = [i for i in body if serial(rows[i]) or rows[i][0].strip().lower().startswith("total")]
    if not hdr or not anchors:
        return rows
    ts = sorted(t for t in tops if t is not None)
    gaps = [b - a for a, b in zip(ts, ts[1:]) if b - a > 0.5]
    pitch = median(gaps) if gaps else 10
    body = [i for i in body if i in anchors
            or min(abs(tops[a] - tops[i]) for a in anchors) <= 2.5 * pitch]
    width = len(rows[0])
    header = [" ".join(rows[i][c] for i in hdr if rows[i][c]) for c in range(width)]
    groups = {a: [a] for a in anchors}
    for i in body:
        if i not in groups:
            groups[min(anchors, key=lambda a: abs(tops[a] - tops[i]))].append(i)
    out = [header]
    for a in anchors:
        idx = sorted(groups[a], key=lambda i: tops[i])
        out.append([" ".join(filter(None, (rows[i][c] for i in idx))) for c in range(width)])
    return out


def anchored_tables(page, base_settings, anchor):
    """Column edges come from the header row's cells; rows come from text lines.
    Fixes tables whose header is ruled/detected but data rows have no column dividers."""
    tbl = next(iter(page.find_tables(base_settings)), None)
    if tbl is None:
        return None
    # Column edges come from THIS page's header row (widths can differ per page)
    cells = [c for c in tbl.rows[0].cells if c]
    if len(cells) >= 2:
        anchor = sorted({round(c[0], 1) for c in cells})
    elif anchor is None:
        return None  # no header on this page and no earlier page to fall back on
    settings = {
        "vertical_strategy": "explicit",
        "explicit_vertical_lines": anchor,
        "horizontal_strategy": "text",
        "snap_tolerance": 3,
        "intersection_tolerance": 5,
    }
    # Rebuild rows from words: group into text lines, assign each word to a column
    y0 = tbl.bbox[1] - 1
    words = [w for w in page.extract_words(x_tolerance=2, y_tolerance=2) if w["top"] >= y0]
    words.sort(key=lambda w: (w["top"], w["x0"]))
    if OPTS["motilal"]:
        drop = set()
        for i in range(len(words) - 3):
            if words[i]["text"].lower() == "page" and words[i + 2]["text"].lower() == "of":
                drop.update(id(x) for x in words[i:i + 4])
        words = [w for w in words if id(w) not in drop]
    # Text left of the first detected edge = a first column missing from the grid
    left = [w for w in words if w["x1"] <= anchor[0] + 1 and w["top"] <= tbl.bbox[3]]
    if left:
        anchor = [round(min(w["x0"] for w in left) - 1, 1), *anchor]
        settings["explicit_vertical_lines"] = anchor
    if OPTS["motilal"]:
        split = []
        for w in words:
            edges = [e for e in anchor[1:] if w["x0"] + 0.5 < e < w["x1"] - 0.5]
            if not edges:
                split.append(w)
                continue
            cs = [c for c in page.chars
                  if abs(c["top"] - w["top"]) < 3 and c["x0"] >= w["x0"] - 0.5
                  and c["x1"] <= w["x1"] + 0.5 and c["text"].strip()]
            cuts = [float("-inf"), *edges, float("inf")]
            pieces = []
            for a, b in zip(cuts, cuts[1:]):
                part = sorted((c for c in cs if a <= (c["x0"] + c["x1"]) / 2 < b),
                              key=lambda c: c["x0"])
                if part:
                    pieces.append(part)
            if len(pieces) > 1 and "".join(c["text"] for c in pieces[0]) in ("-", "("):
                pieces = [pieces[0] + pieces[1], *pieces[2:]]
            for part in pieces:
                split.append({**w, "text": "".join(c["text"] for c in part),
                              "x0": part[0]["x0"], "x1": part[-1]["x1"]})
        words = sorted(split, key=lambda w: (w["top"], w["x0"]))
    lines, tops, line_top = [], [], None
    for w in words:
        if line_top is None or w["top"] - line_top > 3:  # >3pt below = new line
            lines.append([])
            tops.append(w["top"])
            line_top = w["top"]
        lines[-1].append(w)
    pitch = median(b - a for a, b in zip(tops, tops[1:])) if len(tops) > 2 else None
    rows, rtops = [], []
    for i, ln in enumerate(lines):
        if pitch and i and tops[i] - tops[i - 1] > 1.6 * pitch:
            rows.append([""] * len(anchor))  # visible vertical gap = blank row
            rtops.append(None)
        cols = [[] for _ in anchor]
        for w in sorted(ln, key=lambda w: w["x0"]):
            xc = (w["x0"] + w["x1"]) / 2
            cols[max(bisect_right(anchor, xc) - 1, 0)].append(w["text"])
        rows.append([" ".join(c) for c in cols])
        rtops.append(tops[i])
    if OPTS["motilal"]:
        rows = motilal_group(rows, rtops, tbl.rows[0].bbox[3])
    table = normalize(rows)
    return ([table], settings, anchor) if len(table) >= 2 else None


def has_left_text(page, settings):
    """True when words sit left of the detected table edge (first column outside the grid)."""
    tbl = next(iter(page.find_tables(settings)), None)
    if tbl is None:
        return False
    return any(
        w["x1"] <= tbl.bbox[0] + 1 and tbl.bbox[1] <= w["top"] <= tbl.bbox[3]
        for w in page.extract_words(x_tolerance=2, y_tolerance=2)
    )


def find_tables(page, strategy, anchor):
    """Return (tables, label, settings, anchor).
    auto: lines -> text; switches to header-anchored columns if data lands in col 0."""
    names = ["lines", "text"] if strategy in ("auto", "anchored") else [strategy]
    for name in names:
        tables = [normalize(t) for t in page.extract_tables(SETTINGS[name])]
        # Ignore noise: need at least 2 rows and 2 columns
        tables = [t for t in tables if len(t) >= 2 and max(len(r) for r in t) >= 2]
        if not tables:
            continue
        if strategy == "anchored" or (
            strategy == "auto"
            and (any(is_degenerate(t) for t in tables) or has_left_text(page, SETTINGS[name]))
        ):
            res = anchored_tables(page, SETTINGS[name], anchor)
            if res:
                tables, settings, anchor = res
                return tables, f"{name}+anchored", settings, anchor
        return tables, name, SETTINGS[name], anchor
    return [], names[-1], SETTINGS[names[-1]], anchor


def merge_header(t):
    """Split a table into (header, body).
    Header block = the first row plus following rows that continue the row above (text
    directly under text in at least one column). It ends at a blank row, a row that
    sits under no header text, or a row containing a digit (transactions have dates/amounts).
    Per column only adjacent cells are joined; text after a gap in a column is not part
    of the name and is moved to the body (e.g. a sub header)."""
    k = 1
    while (
        k < len(t)
        and any(t[k])
        and not any(re.search(r"\d", c) for c in t[k])
        and any(a and b for a, b in zip(t[k - 1], t[k]))
        and any(t[k][1:])
    ):
        k += 1
    if k == len(t):
        k = 1
    width = max(len(r) for r in t[:k])
    block = [r + [""] * (width - len(r)) for r in t[:k]]
    header, leftover = [], [[""] * width for _ in range(k)]
    for c in range(width):
        col = [r[c] for r in block]
        i = next((j for j, v in enumerate(col) if v), k)
        parts = []
        while i < k and col[i]:
            parts.append(col[i])
            i += 1
        for j in range(i, k):
            leftover[j][c] = col[j]
        header.append(" ".join(parts))
    return header, [r for r in leftover if any(r)] + t[k:]


def split_subheaders(body, n, current):
    """Rows with text only in the first n columns are sub headers: they stay in the
    output as their own rows, and their text is also carried forward as a 'sub_header'
    value on the rows that follow."""
    out, prev_sub = [], False
    for r in body:
        if n and len(r) > n and not any(r[n:]) and any(r[:n]):
            text = " ".join(filter(None, r[:n]))
            current = f"{current} | {text}" if prev_sub and current else text
            prev_sub = True
        else:
            prev_sub = False
        out.append(r + [current])
    return out, current


def drop_spacer_cols(header, body):
    """Remove spacer columns (no header text and no data in any row).
    Returns (header, body, kept column indices)."""
    keep = [
        i for i, h in enumerate(header)
        if h or any(i < len(r) and r[i] for r in body)
    ]
    body = [[r[i] if i < len(r) else "" for i in keep] for r in body]
    return [header[i] for i in keep], body, keep


def unique_names(names):
    seen, out = {}, []
    for i, n in enumerate(names):
        n = n or f"col_{i}"
        seen[n] = seen.get(n, 0) + 1
        out.append(n if seen[n] == 1 else f"{n}_{seen[n]}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", help="short key (" + ", ".join(PDFS) + ") or a PDF path")
    ap.add_argument("--pages", help="e.g. 1-3,5 (1-based). Default: all")
    ap.add_argument("--strategy", choices=["auto", "lines", "text", "anchored"], default="anchored")
    ap.add_argument("--out", default="out")
    ap.add_argument("--no-images", action="store_true", help="skip debug PNGs")
    ap.add_argument("--password", help="password for protected PDFs")
    ap.add_argument("--day-totals", action="store_true",
                    help="move 'Total' rows into a Day Total column (Motilal)")
    ap.add_argument("--subheader-cols", type=int, default=2,
                    help="rows with text only in the first N columns are sub headers (0 = off)")
    args = ap.parse_args()
    OPTS["motilal"] = args.pdf == "motilal"

    out = Path(args.out) / (args.pdf if args.pdf in PDFS else Path(args.pdf).stem)
    out.mkdir(parents=True, exist_ok=True)

    groups, qc, anchor, sub, prev_key = {}, [], None, "", None

    pdf_path = PMS_DIR / PDFS[args.pdf] if args.pdf in PDFS else Path(args.pdf)
    print(f"Using {pdf_path}")
    with pdfplumber.open(pdf_path, password=args.password) as pdf:
        for idx in parse_pages(args.pages, len(pdf.pages)):
            page = pdf.pages[idx]
            pno = idx + 1

            if not (page.extract_text() or "").strip():
                print(f"[p{pno}] no text layer (scanned?) -> needs OCR, skipping")
                continue

            tables, used, used_settings, anchor = find_tables(page, args.strategy, anchor)
            n_rows = 0
            page_header = None
            for t in tables:
                if page_header is None:
                    # each page gets its own header (wrapped lines merged)
                    page_header, t = merge_header(t)
                    page_header, t, keep = drop_spacer_cols(page_header, t)
                    page_header = unique_names(page_header)
                    if tuple(page_header) != prev_key:
                        sub, prev_key = "", tuple(page_header)  # new layout: restart sub header
                else:
                    t = [r for r in t if any(r)]
                    t = [[r[i] if i < len(r) else "" for i in keep] for r in t]
                    if t and t[0] == page_header[: len(t[0])]:
                        t = t[1:]  # header repeated mid-page
                width = len(page_header)
                body = [(r + [""] * width)[:width] for r in t if any(r)]  # pad/truncate, drop blanks
                body, sub = split_subheaders(body, args.subheader_cols, sub)
                if not body:
                    continue
                cols = [*page_header, "sub_header"]
                # pages with identical column names share a sheet
                groups.setdefault(tuple(page_header), []).append(
                    pd.DataFrame(body, columns=cols).assign(page=pno)
                )
                n_rows += len(body)

            qc.append((pno, used, len(tables), n_rows))

            if not args.no_images:
                img = page.to_image(resolution=110)
                img.debug_tablefinder(used_settings)
                img.save(out / f"debug_page_{pno}.png")

    if not groups:
        sys.exit("No tables detected. Try --strategy text, or the PDF may be scanned.")

    sheets = []  # one sheet per distinct set of column names
    for n, frames in enumerate(groups.values(), 1):
        df = pd.concat(frames, ignore_index=True)
        df = df.drop(columns="sub_header")
        txt = df.iloc[:, :3].astype(str).agg(" ".join, axis=1)
        is_tot = txt.str.contains(r"\btotal\b.*\bamount\b", case=False, regex=True)
        is_grand = df.iloc[:, 0].astype(str).str.strip().str.lower().eq("total") & ~is_tot
        if args.day_totals and is_tot.any():
            df["Day Total"] = ""
            last = None
            for i in df.index:
                if is_tot[i]:
                    vals = [v for v in df.drop(columns=["page", "Day Total"]).loc[i] if str(v).strip()]
                    if last is not None and vals:
                        df.at[last, "Day Total"] = vals[-1]
                else:
                    last = i
            df = df[~(is_tot | is_grand)].reset_index(drop=True)
        header = [c for c in df.columns if c != "page"]
        df = df[["page", *header]]

        # Light cleanup: numeric-looking columns -> numbers (handles 1,234.50 and (123.00))
        for c in header:
            s = df[c].str.replace(r"[,\s]", "", regex=True).str.replace(
                r"^\((.*)\)$", r"-\1", regex=True
            )
            num = pd.to_numeric(s, errors="coerce")
            nonblank = df[c].ne("").sum()
            if nonblank and num.notna().sum() / nonblank > 0.9:
                df[c] = num.where(num.notna(), df[c])  # keep text rows (sub headers) as text

        sheets.append(("Transactions" if n == 1 else f"Layout {n}", df, header))
        df.to_csv(out / ("transactions.csv" if n == 1 else f"transactions_{n}.csv"), index=False)

    with pd.ExcelWriter(out / "transactions.xlsx") as xl:
        for name, df, _ in sheets:
            df.to_excel(xl, sheet_name=name, index=False)

    # --- QC report ---
    print("\nPage | strategy        | tables | rows")
    for p, s, nt, nr in qc:
        print(f"{p:>4} | {s:<15} | {nt:>6} | {nr:>4}")
    for name, df, header in sheets:
        print(f"\n=== Sheet '{name}': pages {sorted(df['page'].unique())}, shape {df.shape}")
        print(f"Columns: {header}")
        blank = (df.drop(columns="page").astype(str).eq("") | df.drop(columns="page").isna()).mean()
        print("Blank % per column (high = likely misaligned columns):")
        print((blank * 100).round(1).to_string())
        with pd.option_context("display.width", 200, "display.max_columns", None):
            print(df.head(10).to_string(index=False))
    print(f"\nSaved to {out.resolve()} - open debug_page_*.png to check detection.")


if __name__ == "__main__":
    main()