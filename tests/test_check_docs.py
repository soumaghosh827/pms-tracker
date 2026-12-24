from pathlib import Path

from tools.check_docs import check

ROOT = Path(__file__).resolve().parents[1]
RULES = (ROOT / "docs" / "rules.md").read_text(encoding="utf-8")


def test_rules_doc_matches_the_code():
    assert check(RULES, ROOT) == []


def test_wrong_value_is_reported():
    bad = RULES.replace("`tools/run_quarter.py:--basis` | `year`", "`tools/run_quarter.py:--basis` | `quarter`")
    assert check(bad, ROOT) == ["tools/run_quarter.py:--basis: doc says quarter, code has year"]


def test_missing_name_is_reported():
    bad = RULES.replace(":AMOUNT_GAP`", ":NO_SUCH`")
    assert check(bad, ROOT) == ["pmsgains/service/quarter.py:NO_SUCH: not found in the code"]


def test_no_table_is_a_failure():
    assert check("# empty", ROOT) == ["no code defaults table found"]
