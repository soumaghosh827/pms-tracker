import datetime as dt

import openpyxl
import pytest

from pmsgains.service import onboard
from pmsgains.store import Store

DAY = dt.date(2026, 3, 31)
HEADS = ["Security", "Date", "Opening Qty", "Opening Cost", "Tran Date", "Qty", "Amount", "Sale Date", "Qty",
         "Sell Rate", "LTCG"]


def inputs(tmp_path, held, name="Abc Ltd"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([None, None, 10])
    ws.append(HEADS)
    ws.append(["Abc Ltd (note)", dt.date(2024, 1, 5), 10, 1000])
    ws.append([None, None, None, None, dt.date(2025, 5, 1), 5, 650])
    ws.append([None, None, None, None, None, None, None, dt.date(2025, 6, 1), 12])
    ws.append(["Total", None, 10, 1000])
    wb.save(tmp_path / "h.xlsx")
    ap = openpyxl.Workbook()
    ap.active.append(["Security", "Quantity", "Cost", "Price"])
    ap.active.append([name, held, 390, 150])
    ap.save(tmp_path / "a.xlsx")
    book = tmp_path / "h.xlsx"
    return book, onboard.propose(book, "Sheet")["mapping"], tmp_path / "a.xlsx"


@pytest.mark.parametrize("at_end, held, lot", [(False, 10, "2024-01-05,10.0"), (True, 3, "2025-05-01,3.0")])
def test_lots_match_the_appraisal_and_are_saved(tmp_path, at_end, held, lot):
    book, mapping, appraisal = inputs(tmp_path, held)
    store = Store(tmp_path / "data")
    pms = store.add_pms("A")
    onboard.save(store, pms, book, "Sheet", mapping, at_end, DAY, appraisal, {})
    assert store.export_closing(pms, DAY, tmp_path / "o.csv")
    assert f"Abc Ltd,{lot}" in (tmp_path / "o.csv").read_text()
    assert store.files(pms, DAY)["rates"].read_text().splitlines()[1] == "Abc Ltd,2026-03-31,150.0"
    with pytest.raises(ValueError, match="already set up"):
        onboard.save(store, pms, book, "Sheet", mapping, at_end, DAY, appraisal, {})


def test_quantity_difference_and_unknown_name_block_saving(tmp_path):
    book, mapping, appraisal = inputs(tmp_path, 4, name="Abc Industries")
    report = onboard.check(book, "Sheet", mapping, True, appraisal, {})
    assert report.unknown == ["Abc Industries"] and report.differences
    report = onboard.check(book, "Sheet", mapping, True, appraisal, {"Abc Industries": "S001"})
    assert report.differences == [["Abc Ltd", 3.0, 4.0]]
    store = Store(tmp_path / "data")
    with pytest.raises(ValueError, match="cannot save"):
        onboard.save(store, store.add_pms("A"), book, "Sheet", mapping, True, DAY, appraisal,
                     {"Abc Industries": "S001"})


def test_oversell_and_missing_column_are_reported(tmp_path):
    book, mapping, appraisal = inputs(tmp_path, 3)
    ws = openpyxl.load_workbook(book)
    ws.active["I5"] = 99
    ws.save(book)
    assert "more than is held" in onboard.check(book, "Sheet", mapping, True, appraisal, {}).problems[0]
    with pytest.raises(ValueError, match="choose a column"):
        onboard.check(book, "Sheet", {**mapping, "open_qty": None}, False, appraisal, {})
