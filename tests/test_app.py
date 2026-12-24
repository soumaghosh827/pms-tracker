from pmsgains import app
from pmsgains.store import Store


def test_add_pms_and_show_errors(tmp_path):
    api = app.Api(Store(tmp_path))
    assert api.add_pms("Alpha")["id"] == 1
    assert "IntegrityError" in api.add_pms("alpha")["error"]


def test_setup_and_run_need_every_input(tmp_path):
    api = app.Api(Store(tmp_path))
    assert "four files" in api.setup("1", "2026-06-30")["error"]
    api._picked.update(closing="c", register="r", march="m", last="l")
    assert "quarter-end" in api.setup("1", "2026-06-29")["error"]
    assert "both PDFs" in api.run("1", "2026", "2", "")["error"]
