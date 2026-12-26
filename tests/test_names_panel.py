from pmsgains import app
from pmsgains.store import Store


def test_two_new_spellings_are_joined_and_can_be_undone(tmp_path):
    store = Store(tmp_path)
    api = app.Api(store)
    assert api.save_names("1", {"Abc": "new", "Abc Old Name": "=Abc"})["message"]
    register = store.load_register(1)
    assert register.find("Abc") == register.find("Abc Old Name") == "S001"
    api.undo_names()
    assert store.load_register(1).rows == []
    assert "error" in api.save_names("1", {"Xyz": "=Pqr"})
