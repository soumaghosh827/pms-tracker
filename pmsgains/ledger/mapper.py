"""Turn the extractor's 'Transactions' sheet into core Txn rows."""
from __future__ import annotations

import datetime as dt
import os

import pandas as pd

from pmsgains.core.models import BUY, OTHER, SELL, Txn

SIDES = {"buy": BUY, "sell": SELL}
DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%b-%Y", "%d-%b-%y", "%Y-%m-%d")


def text(value) -> str:
    return "" if pd.isna(value) else str(value).strip()


def number(value) -> float | None:
    s = text(value).replace(",", "")
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        return float(s)
    except ValueError:
        return None


def date(value) -> dt.date | None:
    if isinstance(value, dt.datetime) and not pd.isna(value):
        return value.date()
    s = text(value).split(" ")[0]
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def map_frame(df: pd.DataFrame, file: str = "extract") -> tuple[list[Txn], list[str]]:
    """Return (transactions, problems). Heading rows are skipped."""
    txns, problems = [], []
    for row_no, row in enumerate(df.to_dict("records"), start=2):  # Excel row number
        qty = number(row["Quantity"])
        amount = number(row["Settlement Amount"])
        side = SIDES.get(text(row["Transaction Description"]).lower(), OTHER)
        if side == OTHER and qty is None and amount is None:
            continue
        day = date(row["Tran Date"])
        security = text(row["Security"])
        if day is None or not security:
            problems.append(f"row {row_no}: date or security unreadable")
            continue
        stt = number(row["STT"])
        page = number(row.get("page"))  # PDF page, written by the extractor
        where = f"row {row_no}" if page is None else f"page {page:g}, row {row_no}"
        txns.append(Txn(
            security, day, side,
            None if qty is None else abs(qty),
            number(row["Unit Price"]),
            None if amount is None else abs(amount),
            None if stt is None else abs(stt),
            None,
            text(row["Transaction Description"]),
            row_no,
            f"{file} {where}",
        ))
    return txns, problems


def load(path: str) -> tuple[list[Txn], list[str]]:
    full = os.path.abspath(path)  # folder name tells the quarters apart
    file = f"{os.path.basename(os.path.dirname(full))}/{os.path.basename(full)}"
    return map_frame(pd.read_excel(path, sheet_name="Transactions"), file)


if __name__ == "__main__":
    import sys
    from collections import Counter

    txns, problems = load(sys.argv[1])
    print("Mapped:", dict(Counter(t.side for t in txns)))
    print("Blank quantity/price/amount:",
          sum(None in (t.quantity, t.price, t.settlement_amount) for t in txns))
    if txns:
        print("Dates:", min(t.date for t in txns), "to", max(t.date for t in txns))
    print("Problems:", problems or "none")
