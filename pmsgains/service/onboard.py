"""Set up a PMS from its Holding Statement sheet, checked against the appraisal of the same date."""
from __future__ import annotations

import csv
import datetime as dt
import re
from collections import defaultdict
from dataclasses import dataclass

import openpyxl
from openpyxl.utils import get_column_letter

from pmsgains.ledger.appraisal import is_cash, read_appraisal
from pmsgains.ledger.register import Register, key
from pmsgains.service.quarter import num, to_date
from pmsgains.store import LOT_COLUMNS

OPENING = ("sec", "open_date", "open_qty", "open_cost")
TRADES = ("buy_date", "buy_qty", "buy_amt", "sale_date", "sale_qty")


@dataclass
class Report:
    lots: list
    problems: list[str]
    unknown: list[str]
    differences: list  # [security, app quantity, appraisal quantity]
    costs: list  # [security, app cost, appraisal cost], for information
    register: Register
    appraisal: list


def sheets(path) -> list[str]:
    book = openpyxl.load_workbook(path, read_only=True)
    names = book.sheetnames
    book.close()
    return names


def _rows(path, sheet):
    """(all rows, index of the header row)."""
    book = openpyxl.load_workbook(path, data_only=True, read_only=True)
    rows = list(book[sheet].iter_rows(values_only=True))
    book.close()
    for i, row in enumerate(rows[:20]):
        if row and str(row[0]).strip().lower().startswith("security"):
            return rows, i
    raise ValueError("no header row starting with 'Security' in the first 20 rows")


def propose(path, sheet) -> dict:
    """A column for each field where exactly one heading fits. The person confirms it."""
    rows, h = _rows(path, sheet)
    heads = [str(c or "").strip().lower() for c in rows[h]]

    def first(pattern, start=1):
        return next((i for i in range(start, len(heads)) if re.search(pattern, heads[i])), None)

    buy = first(r"tran.*date|purchase date|buy date")
    sale = first(r"sale date|sell date|date of sale")
    end = first(r"ltcg|stcg|fv|gain", sale + 1) if sale is not None else None
    groups = {"open": (1, buy), "buy": (buy, sale), "sale": (sale, end or len(heads))}
    kinds = {"date": "date", "qty": "qty|quantity", "cost": "cost|amount|value", "amt": "cost|amount|amt|value"}
    mapping = {"sec": 0}
    for field in OPENING[1:] + TRADES:
        group, kind = field.split("_")
        lo, hi = groups[group]
        found = [] if lo is None or hi is None else [i for i in range(lo, hi) if re.search(kinds[kind], heads[i])]
        mapping[field] = found[0] if len(found) == 1 else None
    sample = rows[h + 1:h + 4]
    columns = [f"{get_column_letter(i + 1)}: {rows[h][i] or ''} (e.g. "
               f"{next((str(r[i])[:20] for r in sample if i < len(r) and r[i] is not None), '-')})"
               for i in range(len(heads))]
    return {"mapping": mapping, "columns": columns}


def read(path, sheet, mapping, at_end):
    """Lots per security: the opening columns only, or opening + buys - sales by FIFO."""
    fields = OPENING + (TRADES if at_end else ())
    if any(mapping.get(f) is None for f in fields):
        raise ValueError("choose a column for every field: " + ", ".join(f for f in fields if mapping.get(f) is None))
    rows, h = _rows(path, sheet)
    lots, sales, problems, sums, name = defaultdict(list), defaultdict(list), [], defaultdict(float), ""
    for no, row in enumerate(rows[h + 1:], start=h + 2):
        cell = {f: row[mapping[f]] if mapping[f] < len(row) else None for f in fields}
        text = str(cell["sec"] or "").strip()
        if re.match(r"(grand\s*)?total", text.lower()):
            continue
        name = re.sub(r"(\s*\([^()]*\))+[\s)]*$", "", text).strip() or name  # end notes only
        for group, amount in (("open", "open_cost"), ("buy", "buy_amt"), ("sale", None)):
            if group != "open" and not at_end:
                break
            raw = cell[f"{group}_qty"]
            qty = num(raw)
            if not qty:
                if str(raw or "").strip() not in ("", "-", "0"):
                    problems.append(f"row {no}: unreadable quantity")
                continue
            day = to_date(cell[f"{group}_date"])
            cost = num(cell[amount]) if amount else 0.0
            if not name or day is None or cost is None:
                problems.append(f"row {no}: security, date or cost is missing")
                continue
            sums[f"{group}_qty"] += qty
            if amount:
                sums[amount] += cost
                lots[name].append([day, qty, cost / qty, no])
            else:
                sales[name].append((day, qty, no))
    for field, total in sums.items():  # totals above the header show rows that were missed
        col = mapping[field]
        shown = num(rows[h - 1][col]) if h and col < len(rows[h - 1]) else None
        if shown is not None and abs(shown - total) > 0.01:
            problems.append(f"{field}: sheet total {shown:,.2f}, rows read add to {total:,.2f}")
    for sec, sold in sales.items():
        book = sorted(lots[sec], key=lambda x: x[0])
        for day, qty, no in sorted(sold):
            for lot in book:
                if lot[0] <= day:
                    used = min(lot[1], qty)
                    lot[1] -= used
                    qty -= used
            if qty > 0.001:
                problems.append(f"row {no}: sells {qty:,.3f} more than is held")
    return {s: [x for x in v if x[1] > 0.001] for s, v in lots.items()}, problems, list(lots)


def check(path, sheet, mapping, at_end, appraisal_xlsx, answers) -> Report:
    lots, problems, names = read(path, sheet, mapping, at_end)
    register = Register()
    for name in names:
        register.add(name)
    for name, same_as in answers.items():
        register.add(name, None if same_as == "new" else same_as)
    appraisal = [r for r in read_appraisal(str(appraisal_xlsx)) if not is_cash(r["name"])]
    unknown = sorted({r["name"] for r in appraisal if register.find(r["name"]) is None})
    have, cost, theirs, their_cost, label = (defaultdict(float), defaultdict(float), defaultdict(float),
                                             defaultdict(float), {})
    out = []
    for name, held in lots.items():
        sid = register.find(name)
        for day, qty, unit, no in held:
            label.setdefault(sid, name)
            have[sid] += qty
            cost[sid] += qty * unit
            out.append([name, day.isoformat(), qty, unit, "ok", f"{sheet} row {no}"])
    for r in appraisal:
        sid = register.find(r["name"]) or f"? {key(r['name'])}"
        label.setdefault(sid, r["name"])
        theirs[sid] += r["qty"]
        their_cost[sid] += r["cost"] or 0.0
    ids = sorted(set(have) | set(theirs), key=lambda s: label[s].lower())
    differences = [[label[s], have[s], theirs[s]] for s in ids if abs(have[s] - theirs[s]) > 0.001]
    costs = [[label[s], cost[s], their_cost[s]] for s in ids
             if abs(have[s] - theirs[s]) <= 0.001 and abs(cost[s] - their_cost[s]) > 1]
    return Report(out, problems, unknown, differences, costs, register, appraisal)


def save(store, pms, path, sheet, mapping, at_end, day: dt.date, appraisal_xlsx, answers) -> None:
    if (day.month, day.day) != (3, 31):
        raise ValueError("lots must be as at a 31 March")
    if store.load_register(pms).rows:
        raise ValueError("this PMS is already set up; add a new one")
    r = check(path, sheet, mapping, at_end, appraisal_xlsx, answers)
    if r.problems or r.unknown or r.differences or not r.lots:
        raise ValueError("cannot save until the problems, names and quantity differences are resolved")
    folder = store.folder / "setup" / str(pms)
    folder.mkdir(parents=True, exist_ok=True)
    for name, head, rows in (("closing.csv", LOT_COLUMNS, r.lots),
                             ("rates.csv", ["security", "rate_date", "rate"],
                              [[a["name"], day.isoformat(), a["price"]] for a in r.appraisal])):
        with open(folder / name, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([head, *rows])
    store.add_file(pms, "holding", day, path)
    store.add_file(pms, "appraisal", day, appraisal_xlsx)
    store.add_file(pms, "rates", day, folder / "rates.csv")
    store.save_closing(pms, day, folder / "closing.csv")
    store.save_register(pms, r.register)  # last: a PMS with names counts as set up
