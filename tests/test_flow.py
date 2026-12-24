import datetime as dt
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from pmsgains.service import flow
from pmsgains.store import LOT_COLUMNS, Store

MAR, JUN, SEP = dt.date(2026, 3, 31), dt.date(2026, 6, 30), dt.date(2026, 9, 30)
LOTS = ",".join(LOT_COLUMNS) + "\nAbc,2025-01-01,10,100,ok,x\n"


def setup(tmp_path):
    store = Store(tmp_path / "data")
    for name, text in (("c.csv", LOTS), ("r.csv", "id,name,note\nS001,Abc,main\n"),
                       ("m.csv", "security,rate_date,rate\n"), ("j.csv", "security,rate_date,rate\n\n")):
        (tmp_path / name).write_text(text)
    flow.first_setup(store, 1, JUN, tmp_path / "c.csv", tmp_path / "r.csv",
                     {MAR: tmp_path / "m.csv", JUN: tmp_path / "j.csv"})
    for name in ("s.pdf", "a.pdf"):
        (tmp_path / name).write_bytes(name.encode())
    return store


def fake(monkeypatch, status, others=()):
    def extract(pdf, out, password=None):
        return Path(out) / "transactions.xlsx", list(others)

    def run_quarter(request):
        (Path(request.out) / "closing_30sep26.csv").write_text(LOTS)
        return SimpleNamespace(status=status)

    monkeypatch.setattr(flow, "extract", extract)
    monkeypatch.setattr(flow, "run_quarter", run_quarter)
    monkeypatch.setattr(flow, "read_appraisal", lambda p: [{"name": "Abc", "price": 160.0},
                                                          {"name": "Cash", "price": 1.0}])


def go(store, tmp_path, quarter=2):
    return flow.run(store, 1, 2026, quarter, tmp_path / "s.pdf", tmp_path / "a.pdf")


def test_passed_run_keeps_lots_and_rates_for_next_quarter(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed", ["Layout 2"])
    result = go(store, tmp_path)
    assert result.status == "passed" and "Layout 2" in result.warnings[0]
    assert store.export_closing(1, SEP, tmp_path / "o.csv")
    assert store.files(1, SEP)["rates"].read_text().splitlines()[1:] == ["Abc,2026-09-30,160.0"]


def test_failed_run_saves_no_lots(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "failed")
    assert go(store, tmp_path).status == "failed"
    assert not store.export_closing(1, SEP, tmp_path / "o.csv")


def test_missing_previous_quarter_stops(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")
    assert go(store, tmp_path, quarter=3).status == "stopped"


def test_stop_from_the_run_is_reported(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")

    def stop(request):
        raise flow.Stopped("STOPPED: 1 names are not in the register.")

    monkeypatch.setattr(flow, "run_quarter", stop)
    result = go(store, tmp_path)
    assert (result.status, result.review) == ("stopped", None) and "names" in result.message

def test_new_name_is_confirmed_on_screen_and_the_run_passes(tmp_path, monkeypatch):
    store = setup(tmp_path)
    for day, rate in ((MAR, 120), (JUN, 140)):
        (tmp_path / "rates.csv").write_text(f"security,rate_date,rate\nAbc,{day},{rate}\n")
        store.add_file(1, "rates", day, tmp_path / "rates.csv")

    def extract(pdf, out, password=None):
        if Path(out).name == "statement":
            cols = ["Tran Date", "Security", "Transaction Description", "Quantity", "Unit Price",
                    "Settlement Amount", "STT"]
            rows = [["05/08/2026", "New Co", "Buy", 5, 130, 650, 0]]
        else:
            cols = ["Security", "Quantity", "Cost", "Price"]
            rows = [["Abc", 10, 1000, 150], ["New Co", 5, 650, 135]]
        path = Path(out) / "transactions.xlsx"
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows, columns=cols).to_excel(path, sheet_name="Transactions", index=False)
        return path, []

    monkeypatch.setattr(flow, "extract", extract)
    stopped = go(store, tmp_path)
    assert (stopped.status, stopped.names) == ("stopped", ("New Co",))
    choices = flow.name_choices(store, 1, stopped.names)
    assert choices["names"] == [{"name": "New Co", "suggested": [("S001", "Abc")]}]
    assert choices["securities"] == [("S001", "Abc")]
    flow.confirm_names(store, 1, {"New Co": "new"})
    assert go(store, tmp_path).status == "passed"


def test_names_are_saved_all_together_or_not_at_all(tmp_path):
    store = setup(tmp_path)
    with pytest.raises(ValueError):
        flow.confirm_names(store, 1, {"New Co": "new", "Other": "S999"})
    assert store.load_register(1).find("New Co") is None


def real_run(store, tmp_path, monkeypatch, quantity):
    """Only extraction is faked: the appraisal shows this many Abc shares."""
    for day, rate in ((MAR, 120), (JUN, 140)):
        (tmp_path / "rates.csv").write_text(f"security,rate_date,rate\nAbc,{day},{rate}\n")
        store.add_file(1, "rates", day, tmp_path / "rates.csv")

    def extract(pdf, out, password=None):
        if Path(out).name == "statement":
            cols, rows = ["Tran Date", "Security", "Transaction Description", "Quantity", "Unit Price",
                          "Settlement Amount", "STT"], []
        else:
            cols, rows = ["Security", "Quantity", "Cost", "Price"], [["Abc", quantity, 1000, 150]]
        path = Path(out) / "transactions.xlsx"
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows, columns=cols).to_excel(path, sheet_name="Transactions", index=False)
        return path, []

    monkeypatch.setattr(flow, "extract", extract)


def test_typed_bonus_is_used_and_marked(tmp_path, monkeypatch):
    store = setup(tmp_path)
    real_run(store, tmp_path, monkeypatch, 15)
    flow.add_entry(store, 1, 2026, 2, "S001", "bonus", "2026-08-14", "5")
    result = go(store, tmp_path)
    assert result.status == "passed", result.message
    assert "entered in app" in result.review.read_text(encoding="utf-8")


def test_same_entry_typed_and_in_csv_stops(tmp_path, monkeypatch):
    store = setup(tmp_path)
    real_run(store, tmp_path, monkeypatch, 15)
    flow.add_entry(store, 1, 2026, 2, "S001", "bonus", "2026-08-14", "5")
    (tmp_path / "x.csv").write_text("security,type,date,value\nAbc,Bonus,14/08/2026,5\n")
    result = flow.run(store, 1, 2026, 2, tmp_path / "s.pdf", tmp_path / "a.pdf", tmp_path / "x.csv")
    assert result.status == "stopped" and "also in the CSV" in result.message


@pytest.mark.parametrize("security, kind, day, value", [
    ("S999", "bonus", "2026-08-14", "5"), ("S001", "merger", "2026-08-14", "5"),
    ("S001", "bonus", "2026-06-30", "5"), ("S001", "bonus", "", "5"),
    ("S001", "bonus", "2026-08-14", "0"), ("S001", "bonus", "2026-08-14", "nan"),
])
def test_bad_entry_is_refused(tmp_path, security, kind, day, value):
    with pytest.raises(ValueError):
        flow.add_entry(setup(tmp_path), 1, 2026, 2, security, kind, day, value)


def test_entry_is_listed_once_and_can_be_removed(tmp_path):
    store = setup(tmp_path)
    flow.add_entry(store, 1, 2026, 2, "S001", "split", "2026-09-02", "2")
    with pytest.raises(ValueError):
        flow.add_entry(store, 1, 2026, 2, "S001", "split", "2026-09-02", "2")
    [entry] = store.entries(1, SEP)
    store.remove_entry(1, entry["id"])
    assert store.entries(1, SEP) == []