"""What the app's Run button does: extract both PDFs, run the quarter, keep the results."""
from __future__ import annotations

import csv
import datetime as dt
import math
from dataclasses import dataclass
from pathlib import Path

from pmsgains.core.quarters import fy_quarters
from pmsgains.ledger.appraisal import is_cash, read_appraisal
from pmsgains.ledger.register import Register
from pmsgains.service.extract import extract
from pmsgains.service.quarter import QuarterReport, QuarterRequest, Stopped, run_quarter, to_date
from pmsgains.store import Store


@dataclass(frozen=True)
class Outcome:
    status: str  # "passed", "failed" or "stopped"
    message: str
    review: Path | None
    warnings: tuple[str, ...] = ()
    report: QuarterReport | None = None
    names: tuple[str, ...] = ()


def first_setup(store: Store, pms: int, last_end: dt.date, closing, register, rate_files: dict) -> None:
    """Load what the command line already produced: closing lots, names and {date: rates file}."""
    store.save_closing(pms, last_end, closing)
    store.save_register(pms, Register.load(register))
    for day, path in rate_files.items():
        store.add_file(pms, "rates", day, path)


def name_choices(store: Store, pms: int, names) -> dict:
    """What to offer for each unconfirmed name. Nothing is chosen for the person."""
    register = store.load_register(pms)
    return {"names": [{"name": n, "suggested": register.suggest(n)} for n in names],
            "securities": securities(store, pms)}


def securities(store: Store, pms: int) -> list[tuple[str, str]]:
    """(ID, main spelling), in name order."""
    main = {}
    for sid, spelling, _ in store.load_register(pms).rows:
        if spelling:
            main.setdefault(sid, spelling)
    return sorted(main.items(), key=lambda s: s[1].lower())


def add_entry(store: Store, pms: int, fy: int, quarter: int, security, kind, day, value) -> None:
    q = fy_quarters(fy)[quarter - 1]
    if security not in dict(securities(store, pms)):
        raise ValueError("choose a security")
    if kind not in ("bonus", "split"):
        raise ValueError("choose bonus or split")
    if not day or not q.start < dt.date.fromisoformat(day) <= q.end:
        raise ValueError("the date must be inside the chosen quarter")
    number = float(value or 0)
    if not math.isfinite(number) or number <= 0:
        raise ValueError("the value must be a number above zero")
    if any((e["security"], e["type"], e["date"]) == (security, kind, day) for e in store.entries(pms, q.end)):
        raise ValueError("that entry is already there")
    store.add_entry(pms, q.end, security, kind, dt.date.fromisoformat(day), number)


def merge_actions(store: Store, pms: int, end: dt.date, picked, register: Register, out: Path):
    """One actions file from the picked CSV and the entries typed in the app."""
    entries = store.entries(pms, end)
    if not entries:
        return picked
    rows, seen = [], set()
    if picked:
        with open(picked, newline="", encoding="utf-8-sig") as f:
            for i, r in enumerate(csv.DictReader(f), start=2):
                seen.add((register.find(r["security"]), r["type"].strip().lower(), to_date(r["date"])))
                rows.append([r["security"], r["type"], r["date"], r["value"], f"{Path(picked).name} row {i}"])
    names = dict(securities(store, pms))
    for e in entries:
        if (e["security"], e["type"], dt.date.fromisoformat(e["date"])) in seen:
            raise Stopped(f"STOPPED: the {e['type']} of {names[e['security']]} on {e['date']} is typed in the "
                          "app and also in the CSV. Remove one.")
        rows.append([names[e["security"]], e["type"], e["date"], e["value"], f"entered in app on {e['added']}"])
    path = out / "actions.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["security", "type", "date", "value", "source"])
        w.writerows(rows)
    return path


def confirm_names(store: Store, pms: int, answers: dict) -> None:
    """answers: {name: "new" or a security ID}. Saved all together or not at all."""
    register = store.load_register(pms)
    for name, same_as in answers.items():
        register.add(name, None if same_as == "new" else same_as)
    store.save_register(pms, register)


def run(store: Store, pms: int, fy: int, quarter: int, statement_pdf, appraisal_pdf, actions=None,
        password=None) -> Outcome:
    q = fy_quarters(fy)[quarter - 1]
    out = store.folder / "runs" / str(pms) / q.end.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    review = out / f"q{quarter}_review.html"
    review.unlink(missing_ok=True)  # never show the page of an earlier run

    opening, names = out / "opening.csv", out / "register.csv"
    if not store.export_closing(pms, q.start, opening):
        return Outcome("stopped", f"No closing lots stored for {q.start:%d %b %Y}. Set up or run that quarter.", None)
    register = store.load_register(pms)
    if not register.rows:
        return Outcome("stopped", "No security names stored for this PMS. Run the first setup.", None)
    register.save(names)

    # 31 March (reversal) and the previous quarter-end; the appraisal gives this quarter's rates
    rates = []
    for day in sorted({dt.date(fy, 3, 31), q.start}):
        found = store.files(pms, day).get("rates")
        if found is None:
            return Outcome("stopped", f"No rates stored for {day:%d %b %Y}.", None)
        rates.append(str(found))

    sheets, warnings = {}, []
    for kind, pdf in (("statement", statement_pdf), ("appraisal", appraisal_pdf)):
        kept = store.add_file(pms, kind, q.end, pdf)
        sheets[kind], others = extract(kept, out / kind, password)
        if kind == "statement" and others:
            warnings.append(f"Statement has other table layouts, not read as trades: {', '.join(others)}")

    try:
        if actions:
            actions = store.add_file(pms, "actions", q.end, actions)
        actions = merge_actions(store, pms, q.end, actions, register, out)
        report = run_quarter(QuarterRequest(
            opening=str(opening), statement=str(sheets["statement"]), out=str(out), fy=fy, quarter=quarter,
            rates=tuple(rates), register=str(names), actions=None if actions is None else str(actions),
            appraisal=str(sheets["appraisal"])))
    except Stopped as e:
        return Outcome("stopped", str(e), review if review.is_file() else None, tuple(warnings), names=e.names)

    if report.status != "passed":
        return Outcome("failed", "Checks failed. See the review page.", review, tuple(warnings), report)

    store.save_closing(pms, q.end, out / f"closing_{f'{q.end:%d%b%y}'.lower()}.csv")
    prices = out / f"rates_{q.end.isoformat()}.csv"
    with open(prices, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["security", "rate_date", "rate"])
        w.writerows([r["name"], q.end.isoformat(), r["price"]]
                    for r in read_appraisal(str(sheets["appraisal"])) if not is_cash(r["name"]))
    store.add_file(pms, "rates", q.end, prices)
    return Outcome("passed", "All checks passed.", review, tuple(warnings), report)
