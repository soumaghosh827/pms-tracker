from pmsgains.ledger.register import Register
from pmsgains.service.quarter import load_rates


def test_rate_found_when_ltd_is_inside_the_name(tmp_path):
    name = "Alpha Ltd (Previously. Beta Ltd)"
    register = Register()
    register.add(name)
    path = tmp_path / "rates.csv"
    path.write_text(f"security,rate_date,rate\n{name},2026-03-31,10\n", encoding="utf-8")
    [(stored, _)] = load_rates([path], str)
    assert register.main_key(stored) == register.main_key(name)


def test_previously_name_is_suggested_and_its_rate_found(tmp_path):
    name = "Alpha Ltd Previously. Beta Ltd"
    register = Register()
    sid = register.add(name)
    assert register.suggest("Beta Limited") == [(sid, name)]
    path = tmp_path / "rates.csv"
    path.write_text(f"security,rate_date,rate\n{name},2026-03-31,10\n", encoding="utf-8")
    [(stored, _)] = load_rates([path], str)
    assert register.main_key(stored) == register.main_key(name)