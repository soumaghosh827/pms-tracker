import datetime as dt
from pathlib import Path
from types import SimpleNamespace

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
