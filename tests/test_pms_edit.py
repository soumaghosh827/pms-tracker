import pytest

from pmsgains import app
from pmsgains.store import Store


def test_rename_keeps_names_unique(tmp_path):
    api = app.Api(Store(tmp_path))
    api.add_pms("Alpha")
    api.add_pms("Beta")
    assert "error" in api.rename_pms(1, "beta")
    assert "error" in api.rename_pms(1, "  ")
    assert api.rename_pms(1, "ALPHA")["message"]


def test_delete_leaves_nothing_for_a_reused_id(tmp_path):
    store = Store(tmp_path)
    api = app.Api(store)
    api.add_pms("Alpha")
    api.save_names("1", {"Abc": "new"})
    run = tmp_path / "runs" / "1"
    run.mkdir(parents=True)
    assert api.delete_pms(1)["message"]
    assert not run.exists() and list(tmp_path.glob("deleted/*/runs/1"))
    assert api.add_pms("Beta")["id"] == 1
    assert store.load_register(1).rows == []
    assert "error" in api.undo_names()


def test_delete_unknown_pms(tmp_path):
    assert "error" in app.Api(Store(tmp_path)).delete_pms(9)