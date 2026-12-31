import datetime as dt
from pathlib import Path
from types import SimpleNamespace

import pytest

from pmsgains import app
from pmsgains.service import flow
from tests.test_flow import LOTS, SEP, fake, go, setup

DEC = dt.date(2026, 12, 31)


def test_no_run_has_no_status(tmp_path):
    assert flow.saved(setup(tmp_path), 1, SEP) is None


def test_each_outcome_is_saved(tmp_path, monkeypatch):
    store = setup(tmp_path)
    for status in ("passed", "failed"):
        fake(monkeypatch, status)
        go(store, tmp_path)
        assert flow.saved(store, 1, SEP)["status"] == status
    assert flow.saved(store, 1, SEP)["figures"] is None  # failed figures are never kept


def test_a_run_that_crashes_leaves_no_old_status(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")
    go(store, tmp_path)

    def broken(*args, **kwargs):
        raise RuntimeError("wrong password")

    monkeypatch.setattr(flow, "extract", broken)
    api = app.Api(store)
    api._picked = {"statement": str(tmp_path / "s.pdf"), "appraisal": str(tmp_path / "a.pdf")}
    assert "error" in api.run(1, 2026, 2, "")
    assert flow.saved(store, 1, SEP) is None


def test_a_new_split_marks_the_quarter_and_later_ones(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")

    def run_quarter(request):  # each quarter writes its own closing lots
        name = {2: "closing_30sep26.csv", 3: "closing_31dec26.csv"}[request.quarter]
        (Path(request.out) / name).write_text(LOTS)
        return SimpleNamespace(status="passed")

    monkeypatch.setattr(flow, "run_quarter", run_quarter)
    go(store, tmp_path)
    go(store, tmp_path, quarter=3)
    flow.add_entry(store, 1, 2026, 3, "S001", "split", "2026-11-02", "2")
    assert not flow.saved(store, 1, SEP)["stale"] and flow.saved(store, 1, DEC)["stale"]
    flow.add_entry(store, 1, 2026, 2, "S001", "split", "2026-08-02", "2")
    assert flow.saved(store, 1, SEP)["stale"]


def test_status_for_every_pms(tmp_path, monkeypatch):
    store = setup(tmp_path)
    store.add_pms("A")
    fake(monkeypatch, "passed")
    go(store, tmp_path)
    reply = app.Api(store).quarter_status(2026, 2)
    assert reply[1]["status"] == "passed" and not reply[1]["stale"]


def test_results_give_figures_rows_and_the_evidence_page(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")

    def run_quarter(request):
        out = Path(request.out)
        (out / "closing_30sep26.csv").write_text(LOTS)
        (out / "q2_summary.csv").write_text(
            "security,ltcg,stcg,closing_quantity,notional_closing,notional_movement,reversal\nAbc,5,-2,10,,1,0\n")
        (out / "q2_review.html").write_text("<h1>evidence</h1>")
        return SimpleNamespace(status="passed", ltcg=5.0, stcg=-2.0, checks=(("x", 0),))

    monkeypatch.setattr(flow, "run_quarter", run_quarter)
    go(store, tmp_path)
    found = app.Api(store).results(1, 2026, 2)
    assert found["run"]["figures"]["stcg"] == -2.0 and found["run"]["checks"] == [["x", 0]]
    assert found["rows"] == [{"security": "Abc", "ltcg": 5.0, "stcg": -2.0, "notional": None, "reversal": 0.0}]
    assert "evidence" in found["page"]
    assert app.Api(store).results(1, 2026, 3) == {"run": None, "rows": [], "page": None, "sold": [], "missing": [],
                                                  "repeats": []}


def test_pms_view_has_current_quarters_and_holdings_by_term(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")
    lots = LOTS.replace("Abc,2025-01-01,10,100,ok,x\n", "Abc,2025-01-01,10,100,ok,x\nAbc,2026-05-01,4,100,ok,y\n")

    def run_quarter(request):
        (Path(request.out) / "closing_30sep26.csv").write_text(lots)
        return SimpleNamespace(status="passed", ltcg=5.0, stcg=-2.0, notional_end=7.0)

    monkeypatch.setattr(flow, "run_quarter", run_quarter)
    go(store, tmp_path)
    view = app.Api(store).pms_view(1)
    assert view["history"] == [{"fy": 2026, "quarter": 2, "end": "2026-09-30", "realised": 3.0, "notional": 7.0}]
    assert view["held"] == [["Abc", 14.0, 10.0]]
    assert view["gains"] == {"2026-09-30": [5.0, -2.0]}
    assert view["turns"] == {"Abc": ["2027-05-02", 4.0]}
    flow.mark_stale(store, 1)
    assert app.Api(store).pms_view(1) == {"history": [], "held": [], "gains": {}, "turns": {}}


def test_trace_groups_lots_by_sale_for_a_current_pass_only(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")

    def run_quarter(request):
        out = Path(request.out)
        (out / "closing_30sep26.csv").write_text(LOTS)
        (out / "q2_trail.csv").write_text(
            "security,sale_date,quantity,sale_rate,sale_source,purchase_date,cost_per_unit,buy_source,gain,term,reversal\n"
            "Abc,2026-08-10,5,150,s row 2,2025-01-01,100,o row 2,250,LTCG,\n"
            "Abc,2026-08-10,3,150,s row 2,2026-05-01,120,o row 3,90,STCG,\n"
            "Xyz,2026-08-11,1,10,s row 3,2026-05-01,8,o row 4,2,STCG,\n")
        return SimpleNamespace(status="passed", ltcg=250.0, stcg=92.0)

    monkeypatch.setattr(flow, "run_quarter", run_quarter)
    go(store, tmp_path)
    [sale] = app.Api(store).trace(1, 2026, 2, "Abc")["sales"]
    assert (sale["date"], sale["rate"], sale["source"]) == ("2026-08-10", 150.0, "s row 2")
    assert [(l["bought"], l["quantity"], l["gain"], l["long"]) for l in sale["lots"]] == [
        ("2025-01-01", 5.0, 250.0, True), ("2026-05-01", 3.0, 90.0, False)]
    assert app.Api(store).results(1, 2026, 2)["sold"] == ["Abc", "Xyz"]
    flow.mark_stale(store, 1)
    assert app.Api(store).trace(1, 2026, 2, "Abc") == {"sales": []}


def test_a_typed_rate_is_kept_with_its_source_and_used_in_runs(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")
    used = []

    def run_quarter(request):
        used.append(Path(request.rates[-1]).read_text(encoding="utf-8"))
        (Path(request.out) / "closing_30sep26.csv").write_text(LOTS)
        return SimpleNamespace(status="passed")

    monkeypatch.setattr(flow, "run_quarter", run_quarter)
    flow.add_rate(store, 1, "Abc", "2026-06-30", "10", "exchange site")
    flow.add_rate(store, 1, "Abc", "2026-06-30", "12.5", "exchange site")  # typing again replaces it
    go(store, tmp_path)
    assert used[0].splitlines()[1:] == ["Abc,2026-06-30,12.5,exchange site"]
    for rate, source in (("0", "x"), ("5", "  ")):
        with pytest.raises(ValueError):
            flow.add_rate(store, 1, "Abc", "2026-06-30", rate, source)


def test_a_failed_run_lists_the_missing_rates_until_it_is_run_again(tmp_path, monkeypatch):
    store = setup(tmp_path)

    def run_quarter(request):
        (Path(request.out) / "q2_missing_rates.csv").write_text("security,rate_date\nAbc,2026-06-30\n")
        return SimpleNamespace(status="failed", checks=())

    fake(monkeypatch, "failed")
    monkeypatch.setattr(flow, "run_quarter", run_quarter)
    go(store, tmp_path)
    api = app.Api(store)
    assert api.results(1, 2026, 2)["missing"] == [{"security": "Abc", "day": "2026-06-30"}]
    assert api.add_rate(1, "Abc", "2026-06-30", "12", "exchange site") == {"message": "Price saved."}
    assert api.results(1, 2026, 2)["run"]["stale"]
    assert api.results(1, 2026, 2)["missing"] == []  # a saved price is no longer missing