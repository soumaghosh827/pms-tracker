"""Read an extracted portfolio appraisal. Names are never guessed."""
import re

import openpyxl

from pmsgains.ledger.mapper import number as _number

WANTED = dict(name=r"security", qty=r"quantity$", cost=r"cost$", price=r"(market)?price$")


def number(cell):
    """First number in a cell ('market value accrued income' may share one)."""
    if isinstance(cell, (int, float)):
        return float(cell)
    parts = str(cell or "").split()
    return _number(parts[0]) if parts else None


def read_appraisal(path):
    rows = []
    for ws in openpyxl.load_workbook(path, data_only=True):
        cols = None
        for no, row in enumerate(ws.iter_rows(values_only=True), start=1):
            if cols is None:
                heads = [re.sub(r"[^a-z0-9]", "", str(c or "").lower()) for c in row]
                hit = {k: next((i for i, h in enumerate(heads) if re.match(p, h)), None) for k, p in WANTED.items()}
                if None not in (hit["name"], hit["qty"], hit["price"]):
                    cols = hit
                continue
            r = {k: None if i is None else row[i] for k, i in cols.items()}
            r = {k: v if k == "name" else number(v) for k, v in r.items()}
            if r["name"] and r["qty"] is not None and r["price"] is not None:
                rows.append(dict(r, name=str(r["name"]), where=f"{ws.title} row {no}"))
    if not rows:
        raise ValueError("no appraisal rows with Security, Quantity and Price found")
    return rows


def is_cash(name):
    return name.strip().lower().startswith("cash")
