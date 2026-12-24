import csv
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]

import security_register as tool  # noqa: E402
from pmsgains.ledger.register import Register, key  # noqa: E402

from .test_run_quarter import BUY, SELL, run  # noqa: E402


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)


def test_key_ignores_case_spacing_punctuation_and_ltd():
    assert key("ABC  Ltd.") == key("abc limited") == key("abcltd") == "abclimited"
    assert key("Abc Ltd - Bonus") == "abclimitedbonus"


def test_key_keeps_other_differences():
    assert key("Abc Limited DVR") != key("Abc Limited")


def test_seed_keeps_ids_files_aliases_under_base_and_never_reuses():
    reg, merged = Register.seed({"abcltd": "S001", "xyz": "S002", "xyzbonus": "S003"}, {"xyzbonus": "xyz"})
    assert reg.find("ABC Limited") == "S001"
    assert reg.find("Xyz Bonus") == "S002"
    assert merged == []
    assert reg.add("Pqr") == "S004"


def test_seed_reports_names_merged_by_ltd():
    reg, merged = Register.seed({"abcltd": "S001", "abclimited": "S002"}, {})
    assert merged == [("S002", "S001")]
    assert reg.find("abclimited") == "S001"


def test_save_and_load_keep_retired_ids(tmp_path):
    reg, _ = Register.seed({"xyz": "S001", "xyzbonus": "S002"}, {"xyzbonus": "xyz"})
    reg.save(tmp_path / "r.csv")
    assert Register.load(tmp_path / "r.csv").add("Pqr") == "S003"


def test_unknown_name_is_not_merged_but_suggested():
    reg = Register()
    reg.add("Abc Industries Limited")
    assert reg.find("Abc Industry Limited") is None
    assert reg.suggest("Abc Industry Limited")[0][0] == "S001"


def test_one_spelling_cannot_have_two_ids():
    with pytest.raises(ValueError):
        Register([["S001", "Abc Ltd", ""], ["S002", "Abc Limited", ""]])


def test_confirm_adds_spellings_and_new_securities(tmp_path):
    reg = Register()
    reg.add("Abc")
    reg.save(tmp_path / "r.csv")
    write(tmp_path / "c.csv", [["name", "same_as"], ["Abc Co", "S001"], ["Pqr", "new"]])
    tool.main(["confirm", str(tmp_path / "r.csv"), str(tmp_path / "c.csv")])
    done = Register.load(tmp_path / "r.csv")
    assert (done.find("Abc Co"), done.find("Pqr")) == ("S001", "S002")


@pytest.mark.parametrize("answer", ["", "S009"])
def test_confirm_writes_nothing_on_a_bad_answer(tmp_path, answer):
    reg = Register()
    reg.add("Abc")
    reg.save(tmp_path / "r.csv")
    before = (tmp_path / "r.csv").read_text()
    write(tmp_path / "c.csv", [["name", "same_as"], ["Pqr", "new"], ["Abc Co", answer]])
    with pytest.raises(SystemExit):
        tool.main(["confirm", str(tmp_path / "r.csv"), str(tmp_path / "c.csv")])
    assert (tmp_path / "r.csv").read_text() == before


def test_runner_uses_register_spellings(tmp_path, capsys):
    reg = Register()
    reg.add("Abc")
    reg.add("Abc Co", same_as="S001")
    reg.save(tmp_path / "r.csv")
    sell = (SELL[0], "Abc Co", *SELL[2:])
    code, out = run(tmp_path, capsys, [BUY, sell], extra=["--register", str(tmp_path / "r.csv")])
    assert code == 2, out  # no appraisal given
    assert "new names: 0" in out


def test_runner_stops_on_unknown_name_without_printing_it(tmp_path, capsys):
    reg = Register()
    reg.add("Abc")
    reg.save(tmp_path / "r.csv")
    trade = (BUY[0], "Secretco", *BUY[2:])
    with pytest.raises(SystemExit) as stop:
        run(tmp_path, capsys, [trade], extra=["--register", str(tmp_path / "r.csv")])
    assert "1 names" in str(stop.value) and "Secretco" not in str(stop.value)
    assert "Secretco" in (tmp_path / "out" / "names_to_confirm.csv").read_text()
    assert "Secretco" in (tmp_path / "out" / "q3_review.html").read_text(encoding="utf-8")

