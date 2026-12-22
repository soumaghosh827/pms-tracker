import datetime as dt

from pmsgains.core.quarters import fy_quarters

D = dt.date


def test_fy_quarters_calendar_dates():
    q = fy_quarters(2025)
    assert [x.label for x in q] == ["Q1", "Q2", "Q3", "Q4"]
    assert (q[0].start, q[0].end) == (D(2025, 3, 31), D(2025, 6, 30))
    assert (q[3].start, q[3].end) == (D(2025, 12, 31), D(2026, 3, 31))


def test_rate_date_override_applies_to_rates_only():
    q = fy_quarters(2025, {D(2025, 3, 31): D(2025, 3, 28)})
    assert q[0].start == D(2025, 3, 31)          # trade window unchanged
    assert q[0].prev_rate_date == D(2025, 3, 28)  # rate lookup moved
    assert q[0].rate_date == D(2025, 6, 30)
