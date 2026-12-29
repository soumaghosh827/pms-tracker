"""Map a workbook's layout, formulas and pivot tables without printing names or amounts.

Read-only. Run from the repo folder:
    python tools\\workbook_map.py "path\\to\\workbook.xlsx"
Writes out\\workbook_map.txt
"""
import datetime as dt
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl
from openpyxl.utils import column_index_from_string as col_no, get_column_letter

SHAPE_ROWS = 40  # data rows shown as a type pattern
SAFE_WORDS = {"", "-", "ltcg", "stcg", "lt", "st", "total", "grand total", "buy", "sell", "yes", "no"}
REF = re.compile(r"(?<![A-Za-z0-9_.])(\$?)([A-Z]{1,3})(\$?)(\d+)(?![A-Za-z0-9_(!])")
QUOTED = re.compile(r'"((?:[^"]|"")*)"')


def formula_text(v):
    if isinstance(v, str) and v.startswith("="):
        return v
    text = getattr(v, "text", None)  # array formula
    return text if isinstance(text, str) else None


def mask(formula):
    """Hide typed text and large or decimal numbers inside a formula."""
    def word(m):
        return m.group(0) if m.group(1).strip().lower() in SAFE_WORDS else '"…"'

    parts = re.split(r"('(?:[^']|'')*'|\"(?:[^\"]|\"\")*\")", formula)  # keep sheet names
    for i, part in enumerate(parts):
        if part.startswith('"'):
            parts[i] = QUOTED.sub(word, part)
        elif not part.startswith("'"):
            parts[i] = re.sub(r"(?<![A-Za-z$\[\]\d.])(\d+\.\d+|\d{4,})(?![\d\]])", "N", part)
    return "".join(parts)


def relative(formula, row, col):
    """The same formula copied down or across gives the same pattern."""
    def ref(m):
        c, r = col_no(m.group(2)), int(m.group(4))
        cs = f"C{c}" if m.group(1) else f"C[{c - col}]"
        rs = f"R{r}" if m.group(3) else f"R[{r - row}]"
        return rs + cs

    parts = re.split(r"(\"(?:[^\"]|\"\")*\")", formula)
    return "".join(p if p.startswith('"') else REF.sub(ref, p) for p in parts)


def kind(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return "."
    if formula_text(v):
        return "F"
    if isinstance(v, (dt.date, dt.datetime)):
        return "D"
    if isinstance(v, (int, float)):
        return "N"
    return "T"


def header_row(ws):
    """The row starting with 'Security', else the row with the most text in the first 20."""
    best, most = 1, 0
    for no, row in enumerate(ws.iter_rows(max_row=20, values_only=True), start=1):
        if row and str(row[0]).strip().lower().startswith("security"):
            return no
        texts = sum(kind(v) == "T" for v in row)
        if texts > most:
            best, most = no, texts
    return best


def describe_sheet(ws, out):
    out(f"\n=== Sheet: {ws.title} [{ws.sheet_state}] used range {ws.dimensions}")
    h = header_row(ws)
    out(f"Heading row taken as {h}. Freeze panes: {ws.freeze_panes}")
    for no in range(max(1, h - 2), h + 1):
        cells = []
        for c in ws[no]:
            k = kind(c.value)
            if k == "T" and no >= h - 1:
                cells.append(f"{c.column_letter}={str(c.value).strip()!r}")
            elif k == "F":
                cells.append(f"{c.column_letter}={mask(formula_text(c.value))}")
            elif k != ".":
                cells.append(f"{c.column_letter}=<{k}>")
        out(f"Row {no}: " + ("; ".join(cells) or "empty"))
    merged = [str(m) for m in ws.merged_cells.ranges if m.min_row <= h]
    out(f"Merged cells at the top: {', '.join(sorted(merged)) or 'none'}")

    types, patterns = defaultdict(Counter), defaultdict(dict)
    for row in ws.iter_rows(min_row=h + 1):
        for c in row:
            k = kind(c.value)
            if k == ".":
                continue
            types[c.column_letter][k] += 1
            if k == "F":
                f = mask(formula_text(c.value))
                p = patterns[c.column_letter].setdefault(relative(f, c.row, c.column), [0, c.row, c.row, f])
                p[0] += 1
                p[2] = c.row

    out("\nColumns below the headings (F formula, N typed number, D date, T text):")
    for letter in sorted(types, key=col_no):
        out(f"  {letter}: " + ", ".join(f"{k}={n}" for k, n in sorted(types[letter].items())))
        common = sorted(patterns[letter].values(), key=lambda p: -p[0])
        for count, first, last, example in common[:6]:
            out(f"      {count} cells, rows {first}-{last}, e.g. row {first}: {example}")
        if len(common) > 6:
            out(f"      ... and {len(common) - 6} other formula patterns")

    width = min(ws.max_column, 60)
    out(f"\nShape of the first {SHAPE_ROWS} data rows, columns A to {get_column_letter(width)}:")
    for row in ws.iter_rows(min_row=h + 1, max_row=min(ws.max_row, h + SHAPE_ROWS), max_col=width):
        label = str(row[0].value or "").strip().lower()
        note = "  <- total row" if label.startswith(("total", "grand total")) else ""
        out(f"  {row[0].row:>5} {''.join(kind(c.value) for c in row)}{note}")

    out(f"\nExcel tables: {', '.join(f'{t.name} {t.ref}' for t in ws.tables.values()) or 'none'}")
    hidden = [k for k, d in ws.column_dimensions.items() if d.hidden]
    out(f"Hidden column groups start at: {', '.join(hidden) or 'none'}")
    out(f"Hidden rows: {sum(1 for d in ws.row_dimensions.values() if d.hidden)}")
    out(f"Conditional formats: {len(ws.conditional_formatting)}; "
        f"data validations: {len(ws.data_validations.dataValidation)}; "
        f"charts: {len(ws._charts)}; images: {len(ws._images)}")


def describe_pivot(p, out):
    cache = p.cache
    fields = [f.name for f in cache.cacheFields]
    name = lambda i: "Values" if i == -2 else fields[i]
    src = cache.cacheSource.worksheetSource
    source = "not a sheet range" if src is None else f"sheet={src.sheet} range={src.ref} name={src.name}"
    out(f"\n  Pivot {p.name} at {p.location.ref}; source: {source}")
    out(f"    rows: {[name(f.x) for f in p.rowFields]}")
    out(f"    columns: {[name(f.x) for f in p.colFields]}")
    out(f"    filters: {[name(f.fld) for f in p.pageFields]}")
    out(f"    values: {[(d.name, fields[d.fld], d.subtotal) for d in p.dataFields]}")
    for f in cache.cacheFields:
        if f.formula:
            out(f"    calculated field {f.name}: {mask('=' + f.formula)}")


def main():
    if len(sys.argv) != 2:
        sys.exit('Usage: python tools\\workbook_map.py "workbook.xlsx"')
    book = openpyxl.load_workbook(sys.argv[1], keep_links=True)  # not read-only: pivots are needed
    lines = []
    out = lines.append
    out(f"Sheets in order: {book.sheetnames}")
    out(f"External workbook links: {len(book._external_links)}")
    out("Named ranges: " + (", ".join(f"{n}={mask(d.attr_text)}" for n, d in book.defined_names.items()) or "none"))
    for ws in book.worksheets:
        describe_sheet(ws, out)
        for p in ws._pivots:
            describe_pivot(p, out)
    target = Path("out") / "workbook_map.txt"
    target.parent.mkdir(exist_ok=True)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Written: {target}")


if __name__ == "__main__":
    main()
