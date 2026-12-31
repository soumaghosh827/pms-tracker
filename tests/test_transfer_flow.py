"""Saving a correction, running with it, and removing it. Only the PDF extraction is faked."""
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from pmsgains.service import flow
from pmsgains.store import Store
from tests.test_flow import JUN, MAR, SEP, setup

BOUGHT = "2019-03-10"
SELL = ("05/08/2026", "Abc", "Sell", 4, 150, 600, 0)
BUY = ("10/07/2026", "Abc", "Buy", 5, 130, 650, 0)


def prepare(tmp_path, monkeypatch, trades, closing):
    store = setup(tmp_path)
    for day, rate in ((MAR, 120), (JUN, 140)):
        (tmp_path / "rates.csv").write_text(f"security,rate_date,rate\nAbc,{day},{rate}\n")
        store.add_file(1, "rates", day, tmp_path / "rates.csv")
    fake(monkeypatch, trades, closing)
    return store


def fake(monkeypatch, trades, closing):
    def extract(pdf, out, password=None):
        if Path(out).name == "statement":
            cols = ["Tran Date", "Security", "Transaction Description", "Quantity", "Unit Price",
                    "Settlement Amount", "STT"]
            rows = trades
        else:
            cols, rows = ["Security", "Quantity", "Cost", "Price"], [["Abc", closing, 100 * closing, 150]]
        path = Path(out) / "transactions.xlsx"
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows, columns=cols).to_excel(path, sheet_name="Transactions", index=False)
        return path, []

    monkeypatch.setattr(flow, "extract", extract)


def go(store, tmp_path, quarter=2):
    result = flow.run(store, 1, 2026, quarter, tmp_path / "s.pdf", tmp_path / "a.pdf")
    assert result.status == "passed", (result.message, result.report and result.report.checks)
    return result


def purchase(store, day):
    [found] = [p for p in flow.purchases(store, 1)["purchases"] if p["entered"] == day]
    return found


def correct(store, day, quantity, rate=60, order_by="entry", note="contract note"):
    p = purchase(store, day)
    flow.save_transfer(store, 1, p["source"], day, [{"bought": BOUGHT, "quantity": quantity, "rate": rate}],
                       order_by, note)


def test_purchases_list_shows_the_pms_figures(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [BUY, SELL], 11)
    go(store, tmp_path)
    got = [(p["security"], p["entered"], p["quantity"], p["rate"], p["correction"])
           for p in flow.purchases(store, 1)["purchases"]]
    assert got == [("Abc", "2025-01-01", 10, 100, None), ("Abc", "2026-07-10", 5, 130, None)]
    assert purchase(store, "2026-07-10")["reruns"] == [SEP.isoformat()]


def test_saving_asks_for_a_rerun_which_uses_the_correction(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [SELL], 6)
    assert go(store, tmp_path).report.stcg + go(store, tmp_path).report.ltcg == 200
    correct(store, "2025-01-01", 10)
    assert flow.saved(store, 1, SEP)["stale"]
    assert go(store, tmp_path).report.ltcg == 4 * (150 - 60)
    [sale] = flow.trace(store, 1, 2026, 2, "Abc")["sales"]
    assert [(x["bought"], x["cost"]) for x in sale["lots"]] == [(BOUGHT, 60)]
    assert purchase(store, "2025-01-01")["quantity"] == 10  # the PMS figure is kept


def test_both_dates_carry_into_the_next_quarter(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [SELL], 6)
    go(store, tmp_path)
    correct(store, "2025-01-01", 10)
    go(store, tmp_path)
    fake(monkeypatch, [("05/11/2026", "Abc", "Sell", 2, 150, 300, 0)], 4)
    assert go(store, tmp_path, 3).report.ltcg == 2 * (150 - 60)
    with store._db() as db:
        rows = db.execute("SELECT purchase_date, entry_date, order_date, quantity FROM lots "
                          "WHERE quarter_end = '2026-12-31'").fetchall()
    assert rows == [(BOUGHT, "2025-01-01", "2025-01-01", "4.0")]
    assert purchase(store, "2025-01-01")["quantity"] == 10


def test_corrected_buy_inside_the_quarter_still_balances(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [BUY, SELL], 11)
    go(store, tmp_path)
    correct(store, "2026-07-10", 5, order_by="purchase")
    assert go(store, tmp_path).report.ltcg == 4 * (150 - 60)


def test_removing_a_correction_restores_the_pms_figures(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [SELL], 6)
    go(store, tmp_path)
    correct(store, "2025-01-01", 10)
    go(store, tmp_path)
    flow.remove_transfer(store, 1, purchase(store, "2025-01-01")["correction"]["id"])
    assert flow.saved(store, 1, SEP)["stale"]
    assert go(store, tmp_path).report.ltcg == 200


@pytest.mark.parametrize("quantity, note", [(9, "contract note"), (10, "  ")])
def test_bad_correction_is_not_saved(tmp_path, monkeypatch, quantity, note):
    store = prepare(tmp_path, monkeypatch, [SELL], 6)
    go(store, tmp_path)
    with pytest.raises(ValueError):
        correct(store, "2025-01-01", quantity, note=note)
    assert purchase(store, "2025-01-01")["correction"] is None and not flow.saved(store, 1, SEP)["stale"]


def test_earlier_quarter_must_be_run_again_first(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [SELL], 6)
    go(store, tmp_path)
    correct(store, "2025-01-01", 10)
    result = flow.run(store, 1, 2026, 3, tmp_path / "s.pdf", tmp_path / "a.pdf")
    assert result.status == "stopped" and "30 Sep 2026" in result.message


def test_corrected_purchase_missing_from_the_statement_stops(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [BUY, SELL], 11)
    go(store, tmp_path)
    correct(store, "2026-07-10", 5)
    fake(monkeypatch, [SELL], 6)
    result = flow.run(store, 1, 2026, 2, tmp_path / "s.pdf", tmp_path / "a.pdf")
    assert result.status == "stopped" and "not found" in result.message


def test_runs_made_before_this_change_must_be_run_again_to_list_purchases(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [SELL], 6)
    go(store, tmp_path)
    next((store.folder / "runs" / "1" / SEP.isoformat()).glob("q2_purchases.csv")).unlink()
    assert flow.purchases(store, 1) == {"purchases": [], "run_again": [SEP.isoformat()]}


def test_deleting_a_pms_removes_its_corrections(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [SELL], 6)
    go(store, tmp_path)
    correct(store, "2025-01-01", 10)
    with store._db() as db:
        db.execute("INSERT INTO pms (id, name) VALUES (1, 'One')")
    store.delete_pms(1)
    assert store.transfers(1) == []


def test_an_existing_database_gains_the_new_columns(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    db = sqlite3.connect(folder / "pms.db")
    db.execute("CREATE TABLE lots (pms INTEGER NOT NULL, quarter_end TEXT NOT NULL, security TEXT, "
               "purchase_date TEXT, quantity TEXT, cost_per_unit TEXT, status TEXT, source TEXT)")
    db.execute("INSERT INTO lots VALUES (1, ?, 'Abc', '2025-01-01', '10', '100', 'ok', 'x')", (JUN.isoformat(),))
    db.commit()
    db.close()
    assert Store(folder).export_closing(1, JUN, tmp_path / "o.csv")
    assert (tmp_path / "o.csv").read_text().splitlines()[1] == "Abc,2025-01-01,10,100,ok,x,,"


def test_a_failed_earlier_quarter_blocks_the_next(tmp_path, monkeypatch):
    store = prepare(tmp_path, monkeypatch, [SELL], 6)
    go(store, tmp_path)
    fake(monkeypatch, [SELL], 99)
    assert flow.run(store, 1, 2026, 2, tmp_path / "s.pdf", tmp_path / "a.pdf").status == "failed"
    assert flow.run(store, 1, 2026, 3, tmp_path / "s.pdf", tmp_path / "a.pdf").status == "stopped"
