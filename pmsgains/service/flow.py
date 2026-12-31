"""What the app's Run button does: extract both PDFs, run the quarter, keep the results."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

from pmsgains.core.models import Lot, Transfer, TransferRow
from pmsgains.core.quarters import fy_quarters
from pmsgains.core.rules import is_long
from pmsgains.core.transfer import apply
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
    mark_stale(store, pms, q.end)


def remove_entry(store: Store, pms: int, entry: int) -> None:
    with store._db() as db:
        found = db.execute("SELECT quarter_end FROM actions WHERE pms = ? AND id = ?", (pms, entry)).fetchone()
    store.remove_entry(pms, entry)
    if found:
        mark_stale(store, pms, dt.date.fromisoformat(found[0]))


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


def _status_file(store: Store, pms: int, end: dt.date) -> Path:
    return store.folder / "runs" / str(pms) / end.isoformat() / "status.json"


def saved(store: Store, pms: int, end: dt.date) -> dict | None:
    """The last run of this quarter, or None. An unreadable file counts as not run."""
    try:
        return json.loads(_status_file(store, pms, end).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _trail(store: Store, pms: int, end: dt.date, quarter: int) -> list[dict]:
    """Every lot used by a sale, only for a current pass."""
    run = saved(store, pms, end)
    path = _status_file(store, pms, end).parent / f"q{quarter}_trail.csv"
    if not run or run["stale"] or run["status"] != "passed" or not path.is_file():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def trace(store: Store, pms: int, fy: int, quarter: int, security: str) -> dict:
    """One security's sales, each with the lots it used in the order they were used."""
    sales = {}
    for r in _trail(store, pms, fy_quarters(fy)[quarter - 1].end, quarter):
        if r["security"] != security:
            continue
        sale = sales.setdefault((r["sale_date"], r["sale_source"], r["sale_rate"]), {
            "date": r["sale_date"], "rate": float(r["sale_rate"]), "source": r["sale_source"], "lots": []})
        sale["lots"].append({"bought": r["purchase_date"], "quantity": float(r["quantity"]),
                             "cost": float(r["cost_per_unit"]), "source": r["buy_source"],
                             "gain": float(r["gain"]), "long": r["term"] == "LTCG",
                             "held": float(r["held"]) if r.get("held") else None,
                             "total": float(r["total_held"]) if r.get("total_held") else None})
    return {"sales": list(sales.values())}


def results(store: Store, pms: int, fy: int, quarter: int) -> dict:
    """The last run of a quarter, its gains by security and its evidence page."""
    end = fy_quarters(fy)[quarter - 1].end
    run = saved(store, pms, end)
    rows, page = [], None
    if run:
        folder = _status_file(store, pms, end).parent
        summary = folder / f"q{quarter}_summary.csv"
        if run["status"] != "stopped" and summary.is_file():
            number = lambda text: float(text) if text else None  # a missing value is never zero
            with open(summary, newline="", encoding="utf-8") as f:
                rows = [{"security": r["security"], "ltcg": number(r["ltcg"]), "stcg": number(r["stcg"]),
                         "notional": number(r["notional_closing"]),
                         "reversal": number(r.get("reversal"))} for r in csv.DictReader(f)]
        review = folder / f"q{quarter}_review.html"
        if review.is_file():
            page = review.read_text(encoding="utf-8")
    sold = sorted({r["security"] for r in _trail(store, pms, end, quarter)}, key=str.lower)
    missing, listed = [], _status_file(store, pms, end).parent / f"q{quarter}_missing_rates.csv"
    if run and run["status"] == "failed" and listed.is_file():
        typed, saved_prices = _typed_rates(store, pms), set()
        if typed.is_file():
            with open(typed, newline="", encoding="utf-8") as f:
                saved_prices = {(r["security"], r["rate_date"]) for r in csv.DictReader(f)}
        with open(listed, newline="", encoding="utf-8") as f:
            missing = [{"security": r["security"], "day": r["rate_date"]} for r in csv.DictReader(f)
                       if (r["security"], r["rate_date"]) not in saved_prices]
    if run and run["status"] == "failed":
        found = _status_file(store, pms, end).parent / f"q{quarter}_items.csv"
        if found.is_file():
            with open(found, newline="", encoding="utf-8") as f:
                run["items"] = [r for r in csv.DictReader(f) if r["level"] != "4"]  # 4 is information only
    repeats, listed = [], _status_file(store, pms, end).parent / f"q{quarter}_repeats.csv"
    if run and run["status"] == "failed" and not run["stale"] and listed.is_file():
        with open(listed, newline="", encoding="utf-8") as f:
            repeats = list(csv.DictReader(f))
    return {"run": run, "rows": rows, "page": page, "sold": sold, "missing": missing, "repeats": repeats}


def pms_view(store: Store, pms: int) -> dict:
    """Quarters with a current pass, and the shares held at the end of the latest one."""
    history = []
    for path in sorted((store.folder / "runs" / str(pms)).glob("*/status.json")):
        end = dt.date.fromisoformat(path.parent.name)
        run = saved(store, pms, end)
        if not run or run["stale"] or run["status"] != "passed":
            continue
        f = run["figures"]
        realised = None if None in (f["ltcg"], f["stcg"]) else f["ltcg"] + f["stcg"]
        history.append({"fy": end.year - (end.month <= 3), "quarter": (end.month // 3 + 2) % 4 + 1,
                        "end": end.isoformat(), "realised": realised, "notional": f["notional_end"]})
    held = {}
    if history:
        end = dt.date.fromisoformat(history[-1]["end"])
        with store._db() as db:
            lots = db.execute("SELECT security, purchase_date, quantity FROM lots WHERE pms = ? AND quarter_end = ?",
                              (pms, end.isoformat())).fetchall()
        for name, bought, quantity in lots:
            if bought and quantity and float(quantity) > 0.001:
                row = held.setdefault(name, [name, 0.0, 0.0])
                row[1] += float(quantity)
                if is_long(dt.date.fromisoformat(bought), end):  # if sold on that date
                    row[2] += float(quantity)
    gains, turns = {}, {}  # long and short per quarter; each security's next long-term date
    for h in history:
        f = saved(store, pms, dt.date.fromisoformat(h["end"]))["figures"]
        gains[h["end"]] = [f["ltcg"], f["stcg"]]
    if history:
        for name, bought, quantity in lots:  # the latest quarter's lots, read above
            if name not in held or not bought or not quantity or float(quantity) <= 0.001:
                continue
            day = dt.date.fromisoformat(bought)
            if is_long(day, end):
                continue
            turn = next(d for d in (end + dt.timedelta(n) for n in range(1, 400)) if is_long(day, d)).isoformat()
            if name not in turns or turn < turns[name][0]:
                turns[name] = [turn, float(quantity)]
            elif turn == turns[name][0]:
                turns[name][1] += float(quantity)
    return {"history": history, "held": sorted(held.values(), key=lambda r: r[0].lower()),
            "gains": gains, "turns": turns}


def purchases(store: Store, pms: int) -> dict:
    """Every purchase as the PMS shows it, with any correction and the quarters a change would affect."""
    runs, missing = [], []
    for path in sorted((store.folder / "runs" / str(pms)).glob("*/status.json")):
        end = dt.date.fromisoformat(path.parent.name)
        record = path.parent / f"q{(end.month // 3 + 2) % 4 + 1}_purchases.csv"
        runs.append((end, record))
        run = saved(store, pms, end)
        if not record.is_file() and run and run["status"] != "stopped":
            missing.append(end.isoformat())
    if missing:  # without the first record, a part-sold lot would look like the whole purchase
        return {"purchases": [], "run_again": missing}
    fixes = {(t["source"], t["entered"]): t for t in store.transfers(pms)}
    found = {}
    for end, record in runs:
        if not record.is_file():
            continue
        with open(record, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                key = (r["source"].split("; split x")[0], r["entered"])
                found.setdefault(key, {
                    "security": r["security"], "source": key[0], "entered": key[1],
                    "quantity": float(r["quantity"]), "rate": float(r["cost_per_unit"]),
                    "reruns": [e.isoformat() for e, _ in runs if e >= end], "correction": fixes.get(key)})
    return {"purchases": sorted(found.values(), key=lambda p: (p["security"].lower(), p["entered"])),
            "run_again": []}


def save_transfer(store: Store, pms: int, source: str, entered: str, rows, order_by: str, note: str) -> None:
    """Correct the purchase date and rate of shares moved into the PMS. The PMS figures are kept."""
    note = str(note).strip()
    if not note:
        raise ValueError("Say where the date and rate come from.")
    found = next((p for p in purchases(store, pms)["purchases"]
                  if (p["source"], p["entered"]) == (source, entered)), None)
    if found is None:
        raise ValueError("That purchase was not found. Run the quarter again.")
    clean = [{"bought": dt.date.fromisoformat(r["bought"]).isoformat(), "quantity": float(r["quantity"]),
              "rate": float(r["rate"])} for r in rows]
    if not all(math.isfinite(r["quantity"]) and math.isfinite(r["rate"]) for r in clean):
        raise ValueError("Shares and rate must be numbers.")
    day = dt.date.fromisoformat(entered)
    fix = Transfer(tuple(TransferRow(dt.date.fromisoformat(r["bought"]), r["quantity"], r["rate"])
                         for r in clean), order_by)
    apply(Lot(found["security"], day, found["quantity"], found["rate"], source=source),
          {(source, day): fix})  # refuses a correction that cannot fit
    store.save_transfer(pms, source, entered, order_by, clean, note)
    mark_stale(store, pms, dt.date.fromisoformat(found["reruns"][0]))


def remove_transfer(store: Store, pms: int, transfer: int) -> None:
    found = next((p for p in purchases(store, pms)["purchases"]
                  if p["correction"] and p["correction"]["id"] == transfer), None)
    store.remove_transfer(pms, transfer)
    mark_stale(store, pms, dt.date.fromisoformat(found["reruns"][0]) if found else None)


def mark_stale(store: Store, pms: int, since: dt.date | None = None) -> None:
    """Something changed after these runs: they must be run again."""
    for path in (store.folder / "runs" / str(pms)).glob("*/status.json"):
        end = dt.date.fromisoformat(path.parent.name)
        found = saved(store, pms, end)
        if found and (since is None or end >= since):
            path.write_text(json.dumps({**found, "stale": True}), encoding="utf-8")


def run(store: Store, pms: int, fy: int, quarter: int, statement_pdf, appraisal_pdf, actions=None,
        password=None, progress=lambda stage: None) -> Outcome:
    """Run one quarter and save how it ended. A run that crashes leaves no status."""
    end = fy_quarters(fy)[quarter - 1].end
    path = _status_file(store, pms, end)
    path.unlink(missing_ok=True)  # an old pass is never shown for a new attempt
    result = _run(store, pms, fy, quarter, statement_pdf, appraisal_pdf, actions, password, progress)
    passed, figures = result.status == "passed", None
    if passed:
        figures = {name: getattr(result.report, name, None)
                   for name in ("ltcg", "stcg", "notional_end", "movement", "reversal")}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "status": result.status, "message": result.message, "stale": False, "names": len(result.names), "warnings": result.warnings,
        "ran_at": dt.datetime.now().isoformat(timespec="seconds"), "figures": figures,
        "checks": getattr(result.report, "checks", ())}), encoding="utf-8")
    if passed:  # later quarters started from the lots this run has just replaced
        mark_stale(store, pms, end + dt.timedelta(1))
    return result


def _answers_file(store: Store, pms: int) -> Path:
    return store.folder / "repeats" / f"{pms}.json"


def _answers(store: Store, pms: int) -> dict:
    """{statement PDF fingerprint: {row: "separate" or "same"}}."""
    path = _answers_file(store, pms)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def answer_repeats(store: Store, pms: int, fy: int, quarter: int, answers: dict) -> None:
    """answers: {group number: "separate" or "same"}, for the rows the last run listed."""
    end = fy_quarters(fy)[quarter - 1].end
    folder = _status_file(store, pms, end).parent
    with open(folder / f"q{quarter}_repeats.csv", newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["extra"] == "1"]
    everything = _answers(store, pms)
    mine = everything.setdefault((folder / "statement_id.txt").read_text(encoding="utf-8"), {})
    for r in rows:
        if answers.get(r["group"]) in ("separate", "same"):
            mine[r["row"]] = answers[r["group"]]
    path = _answers_file(store, pms)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(everything), encoding="utf-8")
    mark_stale(store, pms, end)


def _typed_rates(store: Store, pms: int) -> Path:
    return store.folder / "typed_rates" / f"{pms}.csv"


def add_rate(store: Store, pms: int, security: str, day: str, rate, source: str) -> None:
    """Keep a rate typed by the user, with where it came from. Typing it again replaces it."""
    value, source = float(rate), source.strip()
    if not (math.isfinite(value) and value > 0):
        raise ValueError("Type a price above zero.")
    if not source:
        raise ValueError("Say where the price came from.")
    path = _typed_rates(store, pms)
    rows = []
    if path.is_file():
        with open(path, newline="", encoding="utf-8") as f:
            rows = [r for r in list(csv.reader(f))[1:] if r[:2] != [security, day]]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["security", "rate_date", "rate", "source"])
        w.writerows([*rows, [security, day, value, source]])
    mark_stale(store, pms, dt.date.fromisoformat(day))


def _run(store: Store, pms: int, fy: int, quarter: int, statement_pdf, appraisal_pdf, actions, password,
         progress) -> Outcome:
    q = fy_quarters(fy)[quarter - 1]
    out = store.folder / "runs" / str(pms) / q.end.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    review = out / f"q{quarter}_review.html"
    review.unlink(missing_ok=True)  # never show the page of an earlier run

    before = saved(store, pms, q.start)
    if before and (before["stale"] or before["status"] != "passed"):
        return Outcome("stopped", f"Run the quarter ending {q.start:%d %b %Y} again first. It has changed or "
                                  "did not pass, so its closing shares cannot be used.", None)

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

    typed = _typed_rates(store, pms)
    if typed.is_file():
        rates.append(str(typed))

    sheets, warnings = {}, []
    for kind, pdf in (("statement", statement_pdf), ("appraisal", appraisal_pdf)):
        progress("Transaction PDF" if kind == "statement" else "Appraisal PDF")
        kept = store.add_file(pms, kind, q.end, pdf)
        sheets[kind], others = extract(kept, out / kind, password)
        if kind == "statement" and others:
            warnings.append(f"Statement has other table layouts, not read as trades: {', '.join(others)}")

    digest = hashlib.sha256(Path(statement_pdf).read_bytes()).hexdigest()
    (out / "statement_id.txt").write_text(digest, encoding="utf-8")
    answered = _answers(store, pms).get(digest, {})

    progress("Calculation and checks")
    try:
        if actions:
            actions = store.add_file(pms, "actions", q.end, actions)
        actions = merge_actions(store, pms, q.end, actions, register, out)
        report = run_quarter(QuarterRequest(
            opening=str(opening), statement=str(sheets["statement"]), out=str(out), fy=fy, quarter=quarter,
            rates=tuple(rates), register=str(names), actions=None if actions is None else str(actions),
            appraisal=str(sheets["appraisal"]), corrections=store.corrections(pms),
            separate=frozenset(int(row) for row, choice in answered.items() if choice == "separate"),
            same=frozenset(int(row) for row, choice in answered.items() if choice == "same")))
    except Stopped as e:
        return Outcome("stopped", str(e), review if review.is_file() else None, tuple(warnings), names=e.names)

    if report.status != "passed":
        return Outcome("failed", "Checks failed. See the review page.", review, tuple(warnings), report)

    progress("Saving results")
    store.save_closing(pms, q.end, out / f"closing_{f'{q.end:%d%b%y}'.lower()}.csv")
    prices = out / f"rates_{q.end.isoformat()}.csv"
    with open(prices, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["security", "rate_date", "rate"])
        w.writerows([r["name"], q.end.isoformat(), r["price"]]
                    for r in read_appraisal(str(sheets["appraisal"])) if not is_cash(r["name"]))
    store.add_file(pms, "rates", q.end, prices)
    return Outcome("passed", "All checks passed.", review, tuple(warnings), report)
