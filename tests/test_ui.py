import re
from pathlib import Path

from pmsgains import app
from pmsgains.store import Store


def test_old_screen_is_the_default():
    assert app.window_args([]) == {"html": app.PAGE}


def test_new_flag_opens_the_new_screens():
    url = Path(app.window_args(["--new"])["url"])
    assert url == app.UI / "index.html" and url.is_file()


def test_new_screens_work_offline():
    for file in app.UI.glob("*.*"):
        text = file.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
        assert "http://" not in text and "https://" not in text, file.name
    css = (app.UI / "app.css").read_text(encoding="utf-8")
    for ref in re.findall(r"url\([\"']?([^\"')]+)", css):
        assert (app.UI / ref).is_file(), ref


def test_set_up_lists_only_pms_with_names(tmp_path):
    store = Store(tmp_path)
    api = app.Api(store)
    done, _ = store.add_pms("Done"), store.add_pms("New")
    register = store.load_register(done)
    register.add("Abc Ltd")
    store.save_register(done, register)
    assert api.set_up() == [done]
