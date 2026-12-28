import csv

from tests.test_run_quarter import BUY, SELL, run


def trail(tmp_path):
    with open(tmp_path / "out" / "q3_trail.csv", newline="") as f:
        return list(csv.DictReader(f))


def test_each_lot_used_shows_both_sources(tmp_path, capsys):
    code, out = run(tmp_path, capsys, [BUY, (*SELL[:3], 12, 150, 1800)])
    assert code == 2, out  # no appraisal given
    old, new = trail(tmp_path)
    assert (old["quantity"], old["gain"], new["quantity"], new["gain"]) == ("10.0", "500.0", "2.0", "40.0")
    assert old["buy_source"] == "open.csv row 2"
    assert float(old["held"]) == 10 and float(new["held"]) >= 2
    assert float(old["total_held"]) == float(new["total_held"]) >= 12
    assert new["buy_source"].endswith("s.xlsx row 2")
    assert old["sale_source"].endswith("s.xlsx row 3")


def test_source_is_carried_in_the_closing_file(tmp_path, capsys):
    run(tmp_path, capsys, [BUY], actions="Abc,split,2026-10-15,2\n")
    with open(tmp_path / "out" / "closing_31dec26.csv", newline="") as f:
        old, new = list(csv.DictReader(f))
    assert old["source"] == "open.csv row 2; split x2 on 2026-10-15"
    assert new["source"].endswith("s.xlsx row 2; split x2 on 2026-10-15")  # bought before the split

