import datetime as dt
import sqlite3

import pytest

from pmsgains.ledger.register import Register
from pmsgains.store import LOT_COLUMNS, Store

END = dt.date(2026, 9, 30)
HEAD = ",".join(LOT_COLUMNS) + "\n"


def test_pms_names_are_unique(tmp_path):
    store = Store(tmp_path)
    store.add_pms("Alpha")
    with pytest.raises(sqlite3.IntegrityError):
        store.add_pms("alpha")
    assert [n for _, n in Store(tmp_path).pms_list()] == ["Alpha"]


def test_latest_file_wins_and_old_copy_is_kept(tmp_path):
    store, source = Store(tmp_path / "data"), tmp_path / "a.pdf"
    source.write_bytes(b"one")
    first = store.add_file(1, "appraisal", END, source)
    source.write_bytes(b"two")
    second = store.add_file(1, "appraisal", END, source)
    assert first.read_bytes() == b"one" and store.files(1, END) == {"appraisal": second}
    assert store.files(2, END) == {}
    source.write_bytes(b"one")
    store.add_file(1, "appraisal", END, source)
    assert store.files(1, END) == {"appraisal": first}


def test_register_round_trip_keeps_order_per_pms(tmp_path):
    store = Store(tmp_path)
    rows = [["S002", "Xyz", "main"], ["S001", "Abc", "main"], ["S001", "Abc Co", "spelling"]]
    store.save_register(1, Register(rows))
    assert store.load_register(1).rows == rows
    assert store.load_register(2).rows == []


def test_closing_lots_open_the_next_quarter(tmp_path):
    store = Store(tmp_path)
    text = HEAD + "Abc,2025-01-01,10.0,100.5,ok,open.csv row 2,,\n"
    (tmp_path / "c.csv").write_text(text)
    assert store.save_closing(1, END, tmp_path / "c.csv") == 1
    assert store.save_closing(1, END, tmp_path / "c.csv") == 1  # rerun does not double
    assert store.export_closing(1, END, tmp_path / "o.csv")
    assert (tmp_path / "o.csv").read_text() == text
    assert not store.export_closing(2, END, tmp_path / "n.csv")


def test_held_lots_are_refused_and_earlier_lots_stay(tmp_path):
    store = Store(tmp_path)
    (tmp_path / "c.csv").write_text(HEAD + "Abc,2025-01-01,10,100,ok,x\n")
    store.save_closing(1, END, tmp_path / "c.csv")
    (tmp_path / "c.csv").write_text(HEAD + "Abc,2025-01-01,10,100,HELD,x\n")
    with pytest.raises(ValueError):
        store.save_closing(1, END, tmp_path / "c.csv")
    assert store.export_closing(1, END, tmp_path / "o.csv")
