# PMS Gains App, Plan 1: Core Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tested, dependency-free calculation core that does FIFO matching, realised gain, quarter-end notional gain, reversal and PMS-to-company roll-up, and reproduces the current engine's results.

**Architecture:** A new package `pmsgains/core/` holds pure functions and dataclasses: no files, no workbook, no UI, no global state. The old `pms_fifo_engine.py` is not edited; a parity script runs old and new side by side on your real workbook. Later plans (ledger mappers, store, app shell, screens, report) build on these interfaces.

**Tech Stack:** Python 3.10+, standard library only for the core; pytest for tests.

**Spec:** `docs/superpowers/specs/2026-12-22-pms-gains-app-design.md`. Rules come from `PMS_Gains_Calculator_Rule_Book_v1_2.docx`; rule IDs are cited per task.

## Global Constraints

- Core imports the standard library only. No openpyxl, pandas, pywebview or file access inside `pmsgains/core/`.
- Dates are `datetime.date`. Quantities are positive floats; the side comes from `Txn.side`, never from a sign (Rule I1).
- Security names arrive already normalised (lower case, letters and digits only, as `v2.norm` does) and alias-resolved. The core never fuzzy-matches names.
- Cost per buy = Settlement Amount minus STT; proceeds per sell = Settlement Amount plus STT (CH3). Brokerage is a per-unit rate used only for the check (CH1).
- Long-term means the sale date is later than purchase date plus 12 calendar months, with month-end clamping (H1).
- Within a day, buys are processed before sells (O2).
- Quantity tolerance is `EPS = 1e-9`.
- A missing rate gives `None`, never zero (K8). A held security is excluded from every result and listed (K7).
- Tests use made-up data only. Never put real names, amounts or client codes in the repo.
- Windows PowerShell commands; run everything from the project root.

## Review Focus

1. A quarter with no trades must still produce notional gain for the lots held (the old engine drops quarters after the last trade). Test in Task 7.
2. A rate date that differs from the quarter-end (for example 28 Mar for 31 Mar) must move only the rate lookup, not the trade window. Tests in Tasks 4 and 7.
3. A missing rate must give `None` and appear in `rates_needed`, and must make the company report provisional, not silently add zero. Tests in Tasks 7 and 9.
4. Empty input (no transactions, no lots) must return an empty result without crashing. Test in Task 6.
5. A same-day buy and sell must process the buy first and raise a review flag. Tests in Tasks 5 and 6.

## File Structure

| File | Responsibility |
|---|---|
| `pyproject.toml` | pytest settings |
| `pmsgains/core/models.py` | dataclasses shared by every plan |
| `pmsgains/core/rules.py` | add_months, is_long, classify, cost_net, proceeds_net, dedup |
| `pmsgains/core/quarters.py` | `fy_quarters`: quarter windows and rate dates |
| `pmsgains/core/checks.py` | validation that produces flags |
| `pmsgains/core/fifo.py` | `run_fifo`: matching, gains, notional, reversal, closing lots |
| `pmsgains/core/engine.py` | `run_quarters`: dedup, checks, then `run_fifo` |
| `pmsgains/core/rollup.py` | lot, security, PMS and company totals with status |
| `tests/core/*` | one test file per module, plus `helpers.py` |
| `tools/parity_check.py` | old-versus-new comparison on your real workbook (local only) |
| `legacy/` | copy of `pms_fifo_engine.py`, `pms_rules_probe_v2.py`, `pms_rules_probe_v3.py` for the parity check |

---

### Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`, `pmsgains/__init__.py`, `pmsgains/core/__init__.py`, `tests/__init__.py`, `tests/core/__init__.py`, `tests/core/helpers.py`
- Modify: `.gitignore`

**Interfaces:**
- Produces: `tests/core/helpers.py` with `D = dt.date`, `buy(sec, date, qty, amount, row=1, stt=0.0, **kw) -> Txn`, `sell(sec, date, qty, amount, row=2, stt=0.0, **kw) -> Txn`, `lot(sec, date, qty, unit) -> Lot`. `buy` and `sell` set `price = amount / qty`, `settlement_amount = amount + stt` for buys and `amount - stt` for sells, and the description to "Buy" or "Sell".

- [ ] **Step 1: Install pytest and create the files**

```powershell
pip install pytest
mkdir pmsgains\core, tests\core, tools, legacy
New-Item pmsgains\__init__.py, pmsgains\core\__init__.py, tests\__init__.py, tests\core\__init__.py -ItemType File
```

`pyproject.toml`:
```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
```

Append to `.gitignore`:
```text
PMS/
out/
parity_*/
*_LOCAL_ONLY.csv
security_id_map.csv
```

- [ ] **Step 2: Write `tests/core/helpers.py`**

```python
import datetime as dt

from pmsgains.core.models import BUY, SELL, Lot, Txn

D = dt.date


def buy(sec, date, qty, amount, row=1, stt=0.0, **kw):
    return Txn(sec, date, BUY, qty, amount / qty, amount + stt, stt, description="Buy", source_row=row, **kw)


def sell(sec, date, qty, amount, row=2, stt=0.0, **kw):
    return Txn(sec, date, SELL, qty, amount / qty, amount - stt, stt, description="Sell", source_row=row, **kw)


def lot(sec, date, qty, unit):
    return Lot(sec, date, qty, unit)
```

This file imports `pmsgains.core.models`, which Task 2 creates, so do not run pytest yet.

- [ ] **Step 3: Commit**

```powershell
git add pyproject.toml .gitignore pmsgains tests
git commit -m "scaffold pmsgains core and test helpers"
```

---

### Task 2: Models

**Files:**
- Create: `pmsgains/core/models.py`
- Test: `tests/core/test_models.py`

**Interfaces:**
- Produces: the dataclasses below. Every later task uses these names exactly. `rates` everywhere is `Mapping[tuple[str, dt.date], float]` keyed `(security, rate_date)`. `rates_needed` uses the same key shape.

- [ ] **Step 1: Write the failing test** in `tests/core/test_models.py`

```python
from pmsgains.core.models import Lot

from .helpers import D


def test_lot_remaining_defaults_to_quantity():
    assert Lot("A", D(2025, 1, 1), 5, 10.0).remaining == 5
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/core/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError: pmsgains.core.models`

- [ ] **Step 3: Create `pmsgains/core/models.py` with exactly this content**

```python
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
    stt: float = 0.0
    brokerage_per_unit: float | None = None
    description: str = ""
    source_row: int = 0


@dataclass
class Lot:
    security: str
    purchase_date: dt.date | None
    quantity: float | None
    unit_cost: float | None
    remaining: float | None = None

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
```

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/core/test_models.py -v`
Expected: 1 passed

- [ ] **Step 5: Commit**

```powershell
git add pmsgains/core/models.py tests/core/test_models.py
git commit -m "add core models"
```

---

### Task 3: Rules (Rule Book H1, I1, I5, CH3)

**Files:**
- Create: `pmsgains/core/rules.py`
- Test: `tests/core/test_rules.py`

**Interfaces:**
- Consumes: `Txn`, `BUY`, `SELL`, `OTHER` from `models`.
- Produces:
  - `add_months(d: dt.date, n: int) -> dt.date` clamps to month end.
  - `is_long(buy: dt.date, sale: dt.date, months: int = 12) -> bool` is `sale > add_months(buy, months)`.
  - `classify(description: str) -> str` returns `"buy"`, `"sell"` or `"other"`. Corporate-action words (buy back, bonus, split, dividend, reinvest, security out, merger, demerger, rights, transfer) win over buy and sell. A blank or unknown description is `"other"`.
  - `cost_net(t: Txn) -> float` is settlement amount minus STT; `proceeds_net(t: Txn) -> float` is settlement amount plus STT.
  - `dedup(txns: list[Txn]) -> tuple[list[Txn], list[Txn]]` returns `(kept, dropped)`. Key: security, date, description, quantity, price. Order is preserved.

- [ ] **Step 1: Write the failing test** in `tests/core/test_rules.py`

```python
import datetime as dt

from pmsgains.core.models import BUY, OTHER, SELL, Txn
from pmsgains.core.rules import add_months, classify, cost_net, dedup, is_long, proceeds_net

D = dt.date


def test_add_months_clamps_month_end():
    assert add_months(D(2024, 2, 29), 12) == D(2025, 2, 28)


def test_long_term_needs_more_than_12_months():
    assert is_long(D(2024, 5, 10), D(2025, 5, 10)) is False
    assert is_long(D(2024, 5, 10), D(2025, 5, 11)) is True


def test_long_term_leap_day_boundary():
    assert is_long(D(2024, 2, 29), D(2025, 2, 28)) is False
    assert is_long(D(2024, 2, 29), D(2025, 3, 1)) is True


def test_classify():
    assert classify("Buy") == BUY
    assert classify("SELL ") == SELL
    for d in ("Buyback shares", "Dividend reinvest", "Security out", "Bonus", "", "gibberish"):
        assert classify(d) == OTHER


def test_net_amounts_use_settlement_amount_and_stt():
    b = Txn("A", D(2025, 5, 1), BUY, 10, 100.0, 1001.0, 1.0)
    s = Txn("A", D(2025, 6, 1), SELL, 10, 100.0, 999.0, 1.0)
    assert cost_net(b) == 1000.0
    assert proceeds_net(s) == 1000.0


def test_dedup_drops_exact_repeats_and_reports_them():
    t = Txn("A", D(2025, 5, 1), BUY, 10, 100.0, 1000.0, 0.0, None, "Buy", 1)
    kept, dropped = dedup([t, t, Txn("A", D(2025, 5, 2), BUY, 10, 100.0, 1000.0, 0.0, None, "Buy", 3)])
    assert len(kept) == 2 and len(dropped) == 1
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/core/test_rules.py -v`
Expected: FAIL with `ModuleNotFoundError: pmsgains.core.rules`

- [ ] **Step 3: Implement the functions above in `pmsgains/core/rules.py`**

Copy the regular expressions from `classify` in your existing `pms_rules_probe_v2.py` (near `def classify`), but return `"other"` for blank text instead of guessing from the quantity sign.

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/core/test_rules.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```powershell
git add pmsgains/core/rules.py tests/core/test_rules.py
git commit -m "add holding-period, classification, net amount and dedup rules"
```

---

### Task 4: Quarter windows with separate rate dates (Rule Book K3)

**Files:**
- Create: `pmsgains/core/quarters.py`
- Test: `tests/core/test_quarters.py`

**Interfaces:**
- Consumes: `QuarterSpec`.
- Produces: `fy_quarters(start_year: int, rate_dates: Mapping[dt.date, dt.date] | None = None) -> list[QuarterSpec]` returns Q1 to Q4 of the financial year starting 1 April `start_year`. `start` is the previous calendar quarter-end (exclusive), `end` the calendar quarter-end. `rate_date` and `prev_rate_date` default to those dates and are replaced when the mapping has an entry for them (for example `{date(2025,3,31): date(2025,3,28)}`).

- [ ] **Step 1: Write the failing test** in `tests/core/test_quarters.py`

```python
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
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/core/test_quarters.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `fy_quarters` in `pmsgains/core/quarters.py`**

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/core/test_quarters.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```powershell
git add pmsgains/core/quarters.py tests/core/test_quarters.py
git commit -m "add quarter windows with separate rate dates"
```

---

### Task 5: Checks (Rule Book I2, K7, CH1, O2)

**Files:**
- Create: `pmsgains/core/checks.py`
- Test: `tests/core/test_checks.py`

**Interfaces:**
- Consumes: `Txn`, `Lot`, `Flag`, `cost_net`, `proceeds_net`.
- Produces (every function returns flags; `holds=True` means the security is held out of all results):
  - `check_txn(t: Txn) -> list[Flag]` holds on: side `"other"` (kind `"corporate action, needs a ruling"`, and it returns only that flag); quantity missing, zero or negative (`"quantity blank, zero or unreadable"`); settlement amount `None` (`"settlement amount blank or unreadable"`); price `None` (`"price blank or unreadable"`); blank description (`"description blank"`).
  - `check_lot(l: Lot) -> list[Flag]` holds on a missing purchase date (`"opening lot has no purchase date"`) and on missing cost or quantity (`"opening lot has no cost or quantity"`).
  - `check_settlement(t: Txn, tolerance: float = 1.0) -> Flag | None` compares the settlement-based amount with quantity x price plus (buy) or minus (sell) quantity x `brokerage_per_unit`. It returns a non-holding flag `"settlement amount differs from price and brokerage"` when they differ by more than the tolerance, and `None` when any input is missing.
  - `same_day_pairs(txns: list[Txn]) -> list[Flag]` returns one non-holding flag `"buy and sell on the same day (buy processed first)"` per security and date that has both sides.

- [ ] **Step 1: Write the failing test** in `tests/core/test_checks.py`

```python
import datetime as dt

from pmsgains.core.checks import check_lot, check_settlement, check_txn, same_day_pairs
from pmsgains.core.models import OTHER, Lot, Txn

from .helpers import D, buy, sell


def test_clean_txn_has_no_flags():
    assert check_txn(buy("A", D(2025, 5, 1), 10, 1000.0)) == []


def test_corporate_action_holds_the_security():
    t = Txn("A", D(2025, 5, 1), OTHER, 10, 0.0, 0.0, 0.0, None, "Bonus", 4)
    (f,) = check_txn(t)
    assert f.holds and f.kind == "corporate action, needs a ruling"


def test_blank_fields_hold():
    t = Txn("A", D(2025, 5, 1), "buy", 0, None, None, 0.0, None, "", 5)
    kinds = {f.kind for f in check_txn(t)}
    assert kinds == {"quantity blank, zero or unreadable", "settlement amount blank or unreadable",
                     "price blank or unreadable", "description blank"}


def test_opening_lot_without_date_or_cost_holds():
    kinds = {f.kind for f in check_lot(Lot("A", None, 5, None))}
    assert kinds == {"opening lot has no purchase date", "opening lot has no cost or quantity"}
    assert check_lot(Lot("A", D(2025, 1, 1), 5, 10.0)) == []


def test_settlement_check_flags_only_beyond_one_rupee():
    ok = Txn("A", D(2025, 5, 1), "buy", 10, 100.0, 1005.0, 0.0, 0.5, "Buy", 1)  # 10*100 + 10*0.5
    assert check_settlement(ok) is None
    bad = Txn("A", D(2025, 5, 1), "buy", 10, 100.0, 1012.0, 0.0, 0.5, "Buy", 2)  # 7 above 1005
    f = check_settlement(bad)
    assert f.kind == "settlement amount differs from price and brokerage" and not f.holds


def test_same_day_buy_and_sell_is_flagged_not_held():
    flags = same_day_pairs([buy("A", D(2025, 5, 1), 5, 500.0), sell("A", D(2025, 5, 1), 5, 600.0)])
    assert len(flags) == 1 and not flags[0].holds
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/core/test_checks.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement the four functions in `pmsgains/core/checks.py`**

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/core/test_checks.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```powershell
git add pmsgains/core/checks.py tests/core/test_checks.py
git commit -m "add validation checks that raise or hold flags"
```

---

### Task 6: FIFO matching and realised gain (Rule Book G1, G2, H1, O2, K1)

**Files:**
- Create: `pmsgains/core/fifo.py`
- Test: `tests/core/test_fifo.py`

**Interfaces:**
- Consumes: models, `is_long`, `cost_net`, `proceeds_net`.
- Produces: `run_fifo(txns: list[Txn], opening: list[Lot], quarters: list[QuarterSpec], rates: Mapping[tuple[str, dt.date], float], pre_held: frozenset[str] | set[str] = frozenset()) -> EngineResult`.
  - `txns` hold only clean buys and sells; checks happen before this function.
  - Securities in `pre_held` are skipped entirely; their opening lots are copied unchanged into `closing`, and they appear in `held`.
  - Per security, per quarter: events with `start < date <= end` are processed, buys first within a day, then by `source_row`.
  - A buy creates a lot with unit cost `cost_net / quantity`. A sale has proceeds per unit `proceeds_net / quantity` and consumes lots in `purchase_date` order (stable, so ties keep arrival order). Each consumed slice adds a `RealisedLine`.
  - If a sale exceeds what is held: add `Flag("oversell: sale larger than quantity held", ..., holds=True)`, put the security in `held` with `{"oversell"}`, drop all its realised lines and quarter rows, and return its opening lots unchanged in `closing`.
  - `closing` for a completed security holds lots with `quantity = remaining` and `remaining > EPS`.
  - In this task `QuarterRow` notional and reversal fields are `None`; Task 7 fills them.

- [ ] **Step 1: Write the failing test** in `tests/core/test_fifo.py`

```python
import datetime as dt

from pmsgains.core.fifo import run_fifo
from pmsgains.core.quarters import fy_quarters

from .helpers import D, buy, lot, sell

Q = fy_quarters(2025)


def test_sale_consumes_oldest_lot_first_and_splits_term():
    opening = [lot("A", D(2024, 5, 10), 10, 100.0), lot("A", D(2025, 2, 1), 10, 120.0)]
    res = run_fifo([sell("A", D(2025, 6, 11), 15, 2250.0)], opening, Q[:1], {})
    a, b = res.realised
    assert (a.purchase_date, a.quantity, a.gain, a.term) == (D(2024, 5, 10), 10, 500.0, "LTCG")
    assert (b.purchase_date, b.quantity, b.gain, b.term) == (D(2025, 2, 1), 5, 150.0, "STCG")
    (row,) = res.quarters
    assert (row.ltcg, row.stcg, row.closing_quantity) == (500.0, 150.0, 5)


def test_sale_dated_exactly_12_months_after_purchase_is_short_term():
    res = run_fifo([sell("A", D(2025, 5, 10), 1, 150.0)], [lot("A", D(2024, 5, 10), 1, 100.0)], Q[:1], {})
    assert res.realised[0].term == "STCG"


def test_buy_is_processed_before_sale_on_the_same_day():
    txns = [sell("A", D(2025, 5, 1), 5, 600.0, row=1), buy("A", D(2025, 5, 1), 5, 500.0, row=2)]
    res = run_fifo(txns, [], Q[:1], {})
    assert res.realised[0].gain == 100.0 and not res.held


def test_oversell_holds_security_and_excludes_it_from_results():
    res = run_fifo([sell("A", D(2025, 5, 1), 8, 800.0)], [lot("A", D(2025, 1, 1), 5, 100.0)], Q[:1], {})
    assert "A" in res.held and res.realised == [] and res.quarters == []
    assert [(l.quantity, l.unit_cost) for l in res.closing] == [(5, 100.0)]  # opening carried unchanged
    assert res.flags[0].kind == "oversell: sale larger than quantity held"


def test_fractional_quantities_do_not_leave_dust():
    txns = [buy("A", D(2025, 4, 2), 0.3, 30.0), sell("A", D(2025, 4, 3), 0.1, 11.0, row=2),
            sell("A", D(2025, 4, 4), 0.2, 22.0, row=3)]
    res = run_fifo(txns, [], Q[:1], {})
    assert res.quarters[0].closing_quantity == 0 and not res.held


def test_empty_input_returns_empty_result():
    res = run_fifo([], [], Q, {})
    assert (res.realised, res.quarters, res.closing, res.held) == ([], [], [], {})
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/core/test_fifo.py -v`
Expected: FAIL with `ModuleNotFoundError: pmsgains.core.fifo`

- [ ] **Step 3: Implement `run_fifo` in `pmsgains/core/fifo.py`**

Algorithm to follow (it mirrors `run()` in `pms_fifo_engine.py`): copy the opening lots so the caller's list is not mutated; for each security not in `pre_held`, walk the quarters in order; for each quarter, process the in-window events; when a sale is larger than the lots, stop that security. Use `EPS` when comparing remaining quantities so fractional units leave no dust.

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/core/test_fifo.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```powershell
git add pmsgains/core/fifo.py tests/core/test_fifo.py
git commit -m "add FIFO matching and realised gain"
```

---

### Task 7: Notional gain, reversal and rates needed (Rule Book G3, G4, N1 to N4, K8)

**Files:**
- Modify: `pmsgains/core/fifo.py`
- Test: `tests/core/test_notional.py`

**Interfaces:**
- Consumes: `run_fifo` from Task 6.
- Produces (same signature, now filling these):
  - `QuarterRow.notional_closing` = sum over lots still held at the quarter-end of `remaining x (rate at q.rate_date - unit_cost)`; `None` if lots are held and the rate is missing; `0.0` when nothing is held.
  - `notional at previous quarter-end` = the same sum over lots held when the quarter began, using `q.prev_rate_date`.
  - `QuarterRow.notional_movement` = closing minus previous; `None` if either is `None`.
  - `RealisedLine.reversal` and `QuarterRow.reversal`: for each consumed slice whose lot has `purchase_date <= q.start`, `take x (rate at q.prev_rate_date - unit_cost)`; lots bought inside the quarter get `None` on the line and nothing in the total. If the rate is missing, the row's reversal is `None`.
  - `EngineResult.rates_needed` = every `(security, rate_date)` needed at either end of a quarter for lots held then, for completed securities only.
  - Every quarter in `quarters` produces a row, even when there are no trades in it.

- [ ] **Step 1: Write the failing test** in `tests/core/test_notional.py`

```python
from pmsgains.core.fifo import run_fifo
from pmsgains.core.quarters import fy_quarters

from .helpers import D, buy, lot, sell

OPEN = [lot("A", D(2025, 1, 10), 10, 100.0)]
TX = [buy("A", D(2025, 5, 1), 10, 1200.0, row=1), sell("A", D(2025, 6, 10), 15, 2250.0, row=2)]


def test_notional_reversal_and_movement_with_rates():
    q = fy_quarters(2025)[:1]
    rates = {("A", D(2025, 3, 31)): 110.0, ("A", D(2025, 6, 30)): 130.0}
    res = run_fifo(TX, OPEN, q, rates)
    row = res.quarters[0]
    assert row.reversal == 100.0            # 10 old units x (110 - 100); same-quarter buy gets none
    assert row.notional_closing == 50.0     # 5 units x (130 - 120)
    assert row.notional_movement == -50.0   # 50 - 100 (notional at previous quarter-end)
    assert res.realised[0].reversal == 100.0 and res.realised[1].reversal is None


def test_missing_rates_give_none_not_zero_and_are_listed():
    res = run_fifo(TX, OPEN, fy_quarters(2025)[:1], {})
    row = res.quarters[0]
    assert (row.notional_closing, row.notional_movement, row.reversal) == (None, None, None)
    assert res.rates_needed == {("A", D(2025, 3, 31)), ("A", D(2025, 6, 30))}
    assert row.ltcg == 0 and row.stcg == 650.0  # realised gain does not need rates


def test_rate_date_can_differ_from_quarter_end():
    q = fy_quarters(2025, {D(2025, 3, 31): D(2025, 3, 28)})[:1]
    rates = {("A", D(2025, 3, 28)): 110.0, ("A", D(2025, 6, 30)): 130.0}
    assert run_fifo(TX, OPEN, q, rates).quarters[0].reversal == 100.0


def test_quarter_with_no_trades_still_gets_notional_gain():
    q = fy_quarters(2025)[:2]
    rates = {("A", D(2025, 3, 31)): 110.0, ("A", D(2025, 6, 30)): 120.0, ("A", D(2025, 9, 30)): 125.0}
    res = run_fifo([], OPEN, q, rates)
    q2 = res.quarters[1]
    assert (q2.quarter, q2.closing_quantity) == ("Q2", 10)
    assert (q2.notional_closing, q2.notional_movement) == (250.0, 50.0)  # 10*(125-100); 250 - 200
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/core/test_notional.py -v`
Expected: 4 FAIL, notional fields are `None`

- [ ] **Step 3: Extend `run_fifo` in `pmsgains/core/fifo.py`** to fill the fields above.

- [ ] **Step 4: Run the whole suite**

Run: `python -m pytest tests -v`
Expected: all pass

- [ ] **Step 5: Commit**

```powershell
git add pmsgains/core/fifo.py tests/core/test_notional.py
git commit -m "add notional gain, reversal and rates needed"
```

---

### Task 8: Engine orchestrator (Rule Book I2, I5, K7)

**Files:**
- Create: `pmsgains/core/engine.py`
- Test: `tests/core/test_engine.py`

**Interfaces:**
- Consumes: `dedup`, the checks, `run_fifo`.
- Produces: `run_quarters(txns: list[Txn], opening: list[Lot], quarters: list[QuarterSpec], rates: Mapping[tuple[str, dt.date], float], keep_duplicates: bool = False) -> EngineResult`.
  1. Drop duplicates (unless `keep_duplicates`) and flag each as `"exact duplicate row excluded"` (or `"... KEPT"`), non-holding.
  2. Any transaction outside the financial year (1 April to 31 March) of `quarters[0].end` adds `Flag("date outside the financial year", ..., holds=True)`. Then keep only transactions with `quarters[0].start < date <= quarters[-1].end`.
  3. Run `check_txn` on each; a transaction with flags is not passed to the engine, and its security is held. Run `check_settlement` on clean ones.
  4. Run `check_lot` on opening lots and `same_day_pairs` on the clean transactions.
  5. `pre_held` is every security with a holding flag; call `run_fifo`; return its result with the flags prepended and `held` extended by each holding flag's kind.

- [ ] **Step 1: Write the failing test** in `tests/core/test_engine.py`

```python
from pmsgains.core.engine import run_quarters
from pmsgains.core.models import OTHER, Txn
from pmsgains.core.quarters import fy_quarters

from .helpers import D, buy, lot, sell

Q = fy_quarters(2025)[:1]


def test_duplicates_are_excluded_but_flagged():
    t = buy("A", D(2025, 5, 1), 10, 1000.0)
    res = run_quarters([t, t, sell("A", D(2025, 6, 1), 10, 1500.0, row=3)], [], Q, {})
    assert res.quarters[0].stcg == 500.0
    assert [f.kind for f in res.flags] == ["exact duplicate row excluded"]


def test_corporate_action_holds_only_that_security():
    ca = Txn("A", D(2025, 5, 1), OTHER, 5, 0.0, 0.0, 0.0, None, "Bonus", 9)
    txns = [ca, buy("B", D(2025, 5, 2), 1, 10.0), sell("B", D(2025, 5, 3), 1, 12.0, row=3)]
    res = run_quarters(txns, [lot("A", D(2025, 1, 1), 5, 10.0)], Q, {})
    assert set(res.held) == {"A"} and [q.security for q in res.quarters] == ["B"]
    assert [(l.security, l.quantity) for l in res.closing] == [("A", 5)]


def test_trades_outside_the_quarters_are_ignored():
    res = run_quarters([buy("A", D(2025, 3, 30), 1, 10.0)], [], Q, {})
    assert res.quarters == [] and res.closing == []
    assert set(res.held) == {"A"}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/core/test_engine.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `run_quarters` in `pmsgains/core/engine.py`**

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/core/test_engine.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```powershell
git add pmsgains/core/engine.py tests/core/test_engine.py
git commit -m "add engine orchestrator"
```

---

### Task 9: Roll-up from PMS to company

**Files:**
- Create: `pmsgains/core/rollup.py`
- Test: `tests/core/test_rollup.py`

**Interfaces:**
- Consumes: `EngineResult`.
- Produces: dataclasses `Exclusion(pms: str, security: str, reason: str)`, `Totals(realised_ltcg, realised_stcg, notional_closing, notional_movement, reversal)` (all floats, default 0.0), `CompanyReport(by_pms: dict[str, Totals], company: Totals, exclusions: list[Exclusion])` with a `status` property that is `"PROVISIONAL"` when `exclusions` is non-empty and `"FINAL"` otherwise; and `rollup(results: dict[str, EngineResult], quarter: str) -> CompanyReport`.
  - Only rows whose `quarter` label matches are totalled; the company is the sum of the PMS totals.
  - Every held security adds an `Exclusion` whose reason joins its hold reasons.
  - A quarter row with any `None` among notional closing, movement or reversal adds one `Exclusion` ("rate missing: notional and reversal excluded"); realised gains of that row still count and its available figures still add up.

- [ ] **Step 1: Write the failing test** in `tests/core/test_rollup.py`

```python
from pmsgains.core.engine import run_quarters
from pmsgains.core.quarters import fy_quarters
from pmsgains.core.rollup import rollup

from .helpers import D, buy, lot, sell

Q = fy_quarters(2025)[:1]
RATES = {("A", D(2025, 3, 31)): 110.0, ("A", D(2025, 6, 30)): 130.0}
TX = [buy("A", D(2025, 5, 1), 10, 1200.0), sell("A", D(2025, 6, 10), 15, 2250.0, row=2)]
OPEN = [lot("A", D(2025, 1, 10), 10, 100.0)]


def test_company_total_is_sum_of_pms_and_final_when_nothing_excluded():
    one = run_quarters(TX, OPEN, Q, RATES)
    rep = rollup({"P1": one, "P2": one}, "Q1")
    assert rep.status == "FINAL" and rep.exclusions == []
    assert rep.by_pms["P1"].realised_stcg == 650.0
    assert rep.company.realised_stcg == 1300.0 and rep.company.notional_closing == 100.0


def test_missing_rate_makes_report_provisional_with_reason():
    rep = rollup({"P1": run_quarters(TX, OPEN, Q, {})}, "Q1")
    assert rep.status == "PROVISIONAL"
    assert [(e.pms, e.security) for e in rep.exclusions] == [("P1", "A")]
    assert rep.company.realised_stcg == 650.0 and rep.company.notional_closing == 0.0


def test_held_security_is_listed_as_exclusion():
    rep = rollup({"P1": run_quarters([sell("A", D(2025, 5, 1), 11, 1100.0)], OPEN, Q, {})}, "Q1")
    assert rep.status == "PROVISIONAL" and "oversell" in rep.exclusions[0].reason
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/core/test_rollup.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement the dataclasses and `rollup` in `pmsgains/core/rollup.py`**

- [ ] **Step 4: Run the whole suite**

Run: `python -m pytest tests -v`
Expected: 31 passed

- [ ] **Step 5: Commit**

```powershell
git add pmsgains/core/rollup.py tests/core/test_rollup.py
git commit -m "add PMS and company roll-up with provisional status"
```

---

### Task 10: Parity check against the old engine (Rule Book P1)

**Files:**
- Create: `tools/parity_check.py`; copy `pms_fifo_engine.py`, `pms_rules_probe_v2.py`, `pms_rules_probe_v3.py` into `legacy/`

**Interfaces:**
- Consumes: `run_fifo`, `Txn`, `Lot`, `QuarterSpec`; the old module's `run(events, lots, ends, rates)` and global `HELD`.
- Produces: a script run exactly like the old engine, which runs the old engine normally and also runs the new core on the same events, lots, quarter ends and rates, then writes `parity_report.txt` to the `--out` folder. The report holds counts and anonymised IDs only (`S001`), never names or amounts.

- [ ] **Step 1: Create `tools/parity_check.py`**

```python
"""Run the old engine and the new core on the same inputs. Local only; reads your real workbook."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "legacy"))

import pms_fifo_engine as old  # noqa: E402
from pmsgains.core.fifo import run_fifo  # noqa: E402
from pmsgains.core.models import Lot, QuarterSpec, Txn  # noqa: E402

TOL = 0.01
FIELDS = ("ltcg", "stcg", "closing_quantity", "notional_closing", "notional_movement", "reversal")
OUT = {"path": "."}


def num(x):
    return None if x in ("", None) else float(x)


def compare_runs(events, lots, ends, rates):
    pre = frozenset(old.HELD)  # held by the old checks before matching starts
    res_old = old_run(events, lots, ends, rates)
    txns = [Txn(e["sec"], e["date"], e["side"], abs(e["qty"]), e["price"], e["sa"], e["stt"] or 0.0, None,
                e["desc"], e["seq"]) for e in events]
    opening = [Lot(l["sec"], l["date"], l["qty"], l["unit"]) for l in lots]
    quarters = [QuarterSpec(f"Q{i}", ends[i - 1], ends[i], ends[i - 1], ends[i]) for i in range(1, len(ends))]
    new = run_fifo(txns, opening, quarters, rates, pre_held=pre)
    old_rows = {(q["sec"], q["quarter"]): q for q in res_old[1]}
    new_rows = {(q.security, q.quarter): q for q in new.quarters}
    lines = [f"Old rows {len(old_rows)}, new rows {len(new_rows)}"]
    bad = 0
    for key in sorted(set(old_rows) | set(new_rows)):
        o, n = old_rows.get(key), new_rows.get(key)
        if o is None or n is None:
            bad += 1
            lines.append(f"  {old.v2.sid(key[0])} {key[1]}: present in {'old' if o else 'new'} only")
            continue
        for f in FIELDS:
            a, b = num(o[f]), getattr(n, f)
            if (a is None) != (b is None) or (a is not None and abs(a - b) > TOL):
                bad += 1
                lines.append(f"  {old.v2.sid(key[0])} {key[1]} {f} differs")
    held_old, held_new = set(old.HELD), set(new.held)
    if held_old != held_new:
        bad += 1
        lines.append("  held securities differ: " + ", ".join(sorted(old.v2.sid(s) for s in held_old ^ held_new)))
    lines.insert(0, "PARITY OK: 0 differences" if bad == 0 else f"PARITY FAILED: {bad} differences")
    text = "\n".join(lines)
    print(text)
    with open(os.path.join(OUT["path"], "parity_report.txt"), "w", encoding="utf-8") as fh:
        fh.write(text)
    return res_old


old_run = old.run
old.run = compare_runs
if "--out" in sys.argv:
    OUT["path"] = sys.argv[sys.argv.index("--out") + 1]
old.main()
```

- [ ] **Step 2: Copy the three old files into `legacy/`** (no data inside them)

```powershell
copy path\to\pms_fifo_engine.py legacy\
copy path\to\pms_rules_probe_v2.py legacy\
copy path\to\pms_rules_probe_v3.py legacy\
```

- [ ] **Step 3: Run it on FY25-26 (your real workbook, on your machine only)**

```powershell
python tools\parity_check.py "C:\path\to\workbook.xlsx" --fy 25-26 --out .\parity_25_26
```

Expected: the usual engine output followed by `PARITY OK: 0 differences`. The comparison covers realised gains, closing quantities and held securities. Notional and reversal are compared only for rates you pass with `--rates`.

- [ ] **Step 4: If it says `PARITY FAILED`**, read `parity_25_26\parity_report.txt`, which lists anonymised IDs and field names. Fix the core, not the old engine, and rerun. Share the report (IDs only) if you want help.

- [ ] **Step 5: Commit**

```powershell
git add tools/parity_check.py legacy
git commit -m "add old-versus-new parity check"
```

---

## Self-Review (done by the plan author)

1. **Spec coverage:** FIFO per PMS and per security (Tasks 6, 8); realised, notional, reversal (6, 7); both notional figures (7); provisional totals with exclusions (9); configurable long-term months and rate dates (3, 4); lot-level traceability (`RealisedLine` per lot slice, 6); roll-forward (`closing` becomes the next `opening`, 6). Configuration storage, aliases and rulings belong to Plan 3, and the interface to Plan 5.
2. **Type consistency:** `rates` is `Mapping[tuple[str, date], float]` in Tasks 6, 7, 8, 9 and 10; `QuarterSpec` fields match Tasks 4, 6 and 10; `EngineResult.held` is `dict[str, set[str]]` in 6, 8, 9 and 10.
3. **Verified:** the tests above were run against a reference implementation: 31 passed.
4. **Not covered, on purpose:** reading PDFs or workbooks, the store, the interface, Excel export. These are Plans 2 to 6.

## What comes next

Plan 2 (ledger mappers) needs the column-name and transaction-type listing for all 8 PMS. Plan 5 needs a masked screenshot of a gain working sheet.
