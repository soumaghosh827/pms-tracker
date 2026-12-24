import os
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "legacy")]

import run_quarter  # noqa: E402

BUY = ("05/10/2026", "Abc", "Buy", 5, 130, 650)
SELL = ("10/11/2026", "Abc", "Sell", 8, 150, 1200)


def run(tmp_path, capsys, trades, rates=("2026-03-31,120", "2026-09-30,140", "2026-12-31,160"), actions=None, extra=(), lots=""):
    (tmp_path / "open.csv").write_text(
        "security,purchase_date,quantity,cost_per_unit,status\nAbc,2025-01-01,10,100,ok\n" + lots)
    (tmp_path / "rates.csv").write_text("security,rate_date,rate\n" + "".join(f"Abc,{r}\n" for r in rates))
    cols = ["Tran Date", "Security", "Transaction Description", "Quantity", "Unit Price", "Settlement Amount"]
    pd.DataFrame(trades, columns=cols).assign(STT=0).to_excel(
        tmp_path / "s.xlsx", sheet_name="Transactions", index=False)
    args = [str(tmp_path / n) for n in ("open.csv", "s.xlsx", "out", "rates.csv")]
    if actions:
        (tmp_path / "a.csv").write_text("security,type,date,value\n" + actions)
        args += ["--actions", str(tmp_path / "a.csv")]
    code = run_quarter.main(args + list(extra) + ["--fy", "2026", "--quarter", "3"])
    return code, capsys.readouterr().out


def test_quarter_figures(tmp_path, capsys):
    code, out = run(tmp_path, capsys, [BUY, SELL])
    assert code == 0, out
    assert "LTCG: 400.00 | STCG: 0.00" in out      # 8 x (150 - 100)
    assert "Notional at end: 270.00" in out        # 2 x 60 + 5 x 30
    assert "Reversal: 160.00" in out               # 8 x (120 - 100)


def test_split_and_bonus_balance(tmp_path, capsys):
    code, out = run(tmp_path, capsys, [SELL], actions="Abc,split,2026-10-15,2\nAbc,bonus,2026-10-20,5\n")
    assert code == 0, out
    assert "lots at end: 2" in out


@pytest.mark.parametrize("trades, label", [
    ([("05/09/2026", "Abc", "Buy", 5, 130, 650)], "trades dated outside the quarter: 1"),
    ([("05/10/2026", "Abc", "Buy", 50, 130, 650)], "amounts far from quantity x price: 1"),
    ([BUY, BUY], "securities that do not balance: 1"),
    ([("05/10/2026", "Abc", "Sell", 99, 150, 14850)], "securities held back: 1"),
])
def test_problems_fail_the_run(tmp_path, capsys, trades, label):
    code, out = run(tmp_path, capsys, trades)
    assert code == 1
    assert label in out


def test_missing_rate_fails_the_run(tmp_path, capsys):
    code, out = run(tmp_path, capsys, [BUY], rates=("2026-09-30,140",))
    assert code == 1
    assert "securities missing a rate: 1" in out


def test_sold_out_row_is_skipped(tmp_path, capsys):
    code, out = run(tmp_path, capsys, [BUY], lots="Gone,,,,ok\n")
    assert code == 0, out
    assert "securities held back: 0" in out


def test_half_blank_row_is_still_held(tmp_path, capsys):
    code, out = run(tmp_path, capsys, [BUY], lots="Bad,2025-01-01,,100,ok\n")
    assert code == 1
    assert "securities held back: 1" in out