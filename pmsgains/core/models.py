from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

BUY, SELL, OTHER = "buy", "sell", "other"


@dataclass(frozen=True)
class Txn:
    security: str
    date: dt.date
    side: str
    quantity: float
    price: float | None
    settlement_amount: float | None
    stt: float | None = 0.0  # None = blank in the statement
    brokerage_per_unit: float | None = None
    description: str = ""
    source_row: int = 0
    source: str = ""  # where the row came from, for audit


@dataclass
class Lot:
    security: str
    purchase_date: dt.date | None
    quantity: float | None
    unit_cost: float | None
    remaining: float | None = None
    source: str = ""  # where the lot came from, plus later splits

    def __post_init__(self) -> None:
        if self.remaining is None:
            self.remaining = self.quantity


@dataclass(frozen=True)
class Flag:
    kind: str
    security: str
    date: dt.date | None = None
    detail: str = ""
    holds: bool = False


@dataclass(frozen=True)
class Split:
    security: str
    date: dt.date
    ratio: float  # new shares per old share: 1:5 is 5


@dataclass(frozen=True)
class QuarterSpec:
    label: str
    start: dt.date
    end: dt.date
    prev_rate_date: dt.date
    rate_date: dt.date


@dataclass(frozen=True)
class RealisedLine:
    security: str
    quarter: str
    purchase_date: dt.date
    sale_date: dt.date
    quantity: float
    cost_per_unit: float
    proceeds_per_unit: float
    gain: float
    term: str
    reversal: float | None
    buy_source: str = ""
    sale_source: str = ""
    held: float = 0.0  # shares left in the lot just before this sale
    total_held: float = 0.0  # shares left in all lots of the security just before this sale


@dataclass(frozen=True)
class QuarterRow:
    security: str
    quarter: str
    ltcg: float
    stcg: float
    closing_quantity: float
    notional_closing: float | None
    notional_movement: float | None
    reversal: float | None


@dataclass
class EngineResult:
    realised: list[RealisedLine] = field(default_factory=list)
    quarters: list[QuarterRow] = field(default_factory=list)
    closing: list[Lot] = field(default_factory=list)
    rates_needed: set[tuple[str, dt.date]] = field(default_factory=set)
    flags: list[Flag] = field(default_factory=list)
    held: dict[str, set[str]] = field(default_factory=dict)
