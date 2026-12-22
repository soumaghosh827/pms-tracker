"""Financial-year quarter windows with separate rate dates (K3)."""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping

from .models import QuarterSpec


def fy_quarters(start_year: int, rate_dates: Mapping[dt.date, dt.date] | None = None) -> list[QuarterSpec]:
    overrides = rate_dates or {}
    y = start_year
    ends = [dt.date(y, 3, 31), dt.date(y, 6, 30), dt.date(y, 9, 30), dt.date(y, 12, 31), dt.date(y + 1, 3, 31)]
    return [QuarterSpec(f"Q{i}", start, end, overrides.get(start, start), overrides.get(end, end))
            for i, (start, end) in enumerate(zip(ends, ends[1:]), 1)]
