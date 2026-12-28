import datetime as dt

from pmsgains import app
from pmsgains.store import Store


def test_join_separate_and_undo(tmp_path):
    store = Store(tmp_path)
    api = app.Api(store)
    api.save_names("1", {"Abc": "new", "Xyz": "new"})
    store.add_entry(1, dt.date(2026, 9, 30), "S002", "bonus", dt.date(2026, 8, 1), 5)
    assert api.change_name("1", "join", "S001", "S002")["message"]
    assert store.load_register(1).find("Xyz") == "S001"
    assert store.entries(1, dt.date(2026, 9, 30))[0]["security"] == "S001"
    api.undo_change()
    assert store.load_register(1).find("Xyz") == "S002"
    assert store.entries(1, dt.date(2026, 9, 30))[0]["security"] == "S002"
    api.change_name("1", "join", "S001", "S002")
    assert api.change_name("1", "separate", "S001", "Abc")["message"]
    register = store.load_register(1)
    assert register.find("Abc") != register.find("Xyz")
    assert [s["names"] for s in api.securities_list("1")["securities"]] == [["Abc"], ["Xyz"]]
    assert "error" in api.change_name("1", "separate", "S001", "Xyz")


def test_only_the_latest_change_can_be_undone(tmp_path):
    store = Store(tmp_path)
    api = app.Api(store)
    api.save_names("1", {"Abc": "new", "Xyz": "new"})
    api.change_name("1", "join", "S001", "S002")
    assert "error" in api.undo_names()
    api.save_names("1", {"Later": "new"})
    assert "error" in api.undo_change()
    assert store.load_register(1).find("Later")