# PMS Gains App, Plan 2: Quarter Run with Appraisal Check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One callable quarter run that takes closing rates from the appraisal and cannot report success without matching it.

**Architecture:** The logic in `tools/run_quarter.py` moves to `pmsgains/service/quarter.py`, so the command line and the later screen call the same function. Appraisal reading and matching move into the package.

**Tech Stack:** Python, openpyxl, pandas (existing mapper), pytest.

**Spec:** `docs/superpowers/specs/2026-12-22-pms-gains-app-design.md`, build order item 1. This is its first half. Plan 3 covers the store, PDF import and the screen.

## Global Constraints

- Run everything from the project root in PowerShell. Tests use made-up data only.
- `pmsgains/core/` is not changed. `pmsgains/service/` imports nothing from `tools/` or `legacy/`.
- Screen output shows IDs or counts, never security names.
- Quantity tolerance for the appraisal match is `0.001`. Two prices differ when more than `0.01` apart.
- A cost difference is printed, not failed: no limit has been agreed.
- A missing figure is `None`, never zero.
- `python tools\check_docs.py` passes after every task.

## Review Focus

1. Appraisal of the wrong quarter or PMS: quantities differ and the run fails (Task 4).
2. One security on several appraisal rows: quantities are added (Task 3).
3. A security in the appraisal that the app does not hold (missed buy or bonus): fails (Task 3).
4. Cash lines: ignored. Any other unknown spelling stops the run for confirmation (Tasks 3 and 4).
5. A file with no recognisable headings or rows: stops, and never reports "0 differences" (Task 2).

Not covered: an appraisal of the wrong date with identical quantities passes, with wrong rates. Check the date on the PDF.

## File Structure

| File | Responsibility |
|---|---|
| `pmsgains/service/__init__.py` | empty |
| `pmsgains/service/quarter.py` | run one quarter, write the result files |
| `pmsgains/ledger/appraisal.py` | read an extracted appraisal, match it to lots |
| `tools/run_quarter.py` | arguments, workbook bonus rows, printing |

---

### Task 1: Move the quarter run into the package

**Files:**
- Create: `pmsgains/service/__init__.py`, `pmsgains/service/quarter.py`
- Modify: `tools/run_quarter.py`, `docs/rules.md` (the `AMOUNT_GAP` row), `tests/test_check_docs.py`
- Test: `tests/test_run_quarter.py` (unchanged; it proves behaviour is the same)

**Interfaces (produces):**

```python
class Stopped(Exception): ...          # message starts "STOPPED:"

@dataclass(frozen=True)
class QuarterRequest:
    opening: str
    statement: str
    out_dir: str
    fy: int
    quarter: int
    rate_files: tuple[str, ...] = ()
    register: str | None = None
    aliases: str | None = None
    actions: str | None = None
    basis: str = "year"
    extra: Callable[[QuarterSpec, Callable[[str], str]], list[Txn]] | None = None  # (quarter, name_to_key)
    appraisal: str | None = None       # used from Task 4

@dataclass(frozen=True)
class QuarterReport:
    trades: int; bonus_rows: int; new_names: int; completed: int; lots: int; trail_lines: int
    ltcg: float; stcg: float
    notional_start: float | None; notional_end: float | None
    movement: float | None; reversal: float | None
    checks: tuple[tuple[str, int], ...]
    status: str                        # "passed" or "failed"; Task 4 adds "unchecked"

def run_quarter(request: QuarterRequest) -> QuarterReport
```

- [ ] **Step 1:** Run `pytest -q`. Expected: `75 passed`.
- [ ] **Step 2:** Move `balance`, `load_actions`, `AMOUNT_GAP` and the body of `main` into `quarter.py`. Every `sys.exit` becomes `raise Stopped`. For dates and numbers use `date` and `number` from `pmsgains/ledger/mapper.py`. Name normalising is `re.sub(r"[^a-z0-9]", "", str(s).lower())`. Rate files have columns `security,rate_date,rate`.
- [ ] **Step 3:** Leave `workbook_rows` in the tool and pass it as `extra`. `main` builds the request, prints the report as today, returns `0` or `1`, and turns `Stopped` into `sys.exit(str(e))`. Keep the `--basis` option there.
- [ ] **Step 4:** In `docs/rules.md` and the two expected strings in `tests/test_check_docs.py`, change the `AMOUNT_GAP` location to `pmsgains/service/quarter.py`.
- [ ] **Step 5:** Run `pytest -q` and `python tools\check_docs.py`. Expected: `75 passed`, `Docs match the code defaults.`
- [ ] **Step 6:** Commit: `move quarter run into pmsgains.service`.

### Task 2: Read an appraisal

**Files:** Create `pmsgains/ledger/appraisal.py`, `tests/test_appraisal.py`

**Interfaces (produces):**

```python
@dataclass(frozen=True)
class Holding:
    name: str; quantity: float; price: float
    cost: float | None; value: float | None; where: str   # "<sheet> row <n>"

def read_appraisal(path: str) -> list[Holding]   # ValueError if no headings or no rows
```

- [ ] **Step 1: Write the failing tests**

```python
import pandas as pd
import pytest
from pmsgains.ledger.appraisal import read_appraisal

COLS = ["Security", "Quantity", "Unit Cost", "Cost", "Price", "Market Value"]

def book(path, rows, cols=COLS):
    pd.DataFrame(rows, columns=cols).to_excel(path, sheet_name="Transactions", index=False)
    return str(path)

def test_reads_rows_and_takes_total_cost(tmp_path):
    h, = read_appraisal(book(tmp_path / "a.xlsx", [["Abc", "1,000", 90, "90,000", 100, "100,000 25"]]))
    assert (h.name, h.quantity, h.cost, h.price, h.value) == ("Abc", 1000, 90000, 100, 100000)
    assert h.where == "Transactions row 2"

@pytest.mark.parametrize("cols, rows", [(["A", "B"], [["x", 1]]), (COLS, [])])
def test_unusable_file_stops(tmp_path, cols, rows):
    with pytest.raises(ValueError):
        read_appraisal(book(tmp_path / "a.xlsx", rows, cols))
```

- [ ] **Step 2:** Run `pytest tests\test_appraisal.py -q`. Expected: FAIL, module not found.
- [ ] **Step 3:** Implement by moving `appraisal_rows` and `number` from `tools/appraisal_rates.py`. Keep its heading patterns: `security`, `quantity$`, `cost$`, `(market)?price$`, `marketvalue`. The old tool stays as it is.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `read appraisal holdings`.

### Task 3: Match the appraisal to the closing lots

**Files:** Modify `pmsgains/ledger/appraisal.py`, `tests/test_appraisal.py`

**Interfaces:**
- Consumes: `Holding`, `pmsgains.core.models.Lot`, `pmsgains.ledger.register.key`
- Produces:

```python
def is_cash(name: str) -> bool                    # key(name) starts with "cash"

@dataclass(frozen=True)
class Match:
    matched: int
    differences: tuple[tuple[str, float, float], ...]   # (security, appraisal qty, app qty)
    missing: tuple[str, ...]      # held by the app, not in the appraisal
    extra: tuple[str, ...]        # in the appraisal, not held by the app
    bad_value: tuple[str, ...]    # rows where qty x price is not market value
    price_clash: tuple[str, ...]
    cost_app: float               # matched securities only
    cost_appraisal: float

def match(lots: list[Lot], holdings: list[Holding], group: Callable[[str], str]) -> Match
```

`group` turns an appraisal name into the key that `Lot.security` uses.

- [ ] **Step 1: Write the failing tests**

```python
import datetime as dt
from pmsgains.core.models import Lot
from pmsgains.ledger.appraisal import Holding, match

def lot(sec, qty, cost=10):
    return Lot(sec, dt.date(2025, 1, 1), qty, cost)

def holding(name, qty, price=20, value=None):
    return Holding(name, qty, price, qty * 10, qty * price if value is None else value, name)

def test_split_rows_are_added_and_cash_is_ignored():
    m = match([lot("abc", 10)], [holding("Abc", 4), holding("Abc", 6), holding("Cash", 500, 1)], str.lower)
    assert (m.matched, m.differences, m.missing, m.extra) == (1, (), (), ())
    assert (m.cost_app, m.cost_appraisal) == (100, 100)

def test_every_kind_of_mismatch_is_listed():
    m = match([lot("abc", 10), lot("gone", 1), lot("sold", 0)],
              [holding("Abc", 9), holding("New", 1, value=999)], str.lower)
    assert m.differences == (("abc", 9, 10),)
    assert (m.missing, m.extra, m.bad_value) == (("gone",), ("new",), ("New",))

def test_two_prices_for_one_security():
    m = match([lot("abc", 2)], [holding("Abc", 1, 20), holding("Abc", 1, 21)], str.lower)
    assert m.price_clash == ("abc",)
```

- [ ] **Step 2:** Run `pytest tests\test_appraisal.py -q`. Expected: FAIL, cannot import `match`.
- [ ] **Step 3:** Implement. Held means total lot `quantity` above `0.001`. A value is bad when it differs from quantity × price by more than `max(1.0, value * 1e-4)`. No fuzzy matching.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `match appraisal to closing lots`.

### Task 4: Make the match part of the run

**Files:** Modify `pmsgains/service/quarter.py`, `tools/run_quarter.py`, `tests/test_run_quarter.py`

**Interfaces:** Consumes `read_appraisal`, `is_cash`, `match`. Produces `status == "unchecked"`, exit code `2`, and the option `--appraisal`.

- [ ] **Step 1: Change the tests.** Add `held=None` to the `run` helper:

```python
    if held is not None:
        pd.DataFrame([[n, q, 100, q * 100, 160, q * 160] for n, q in held],
                     columns=["Security", "Quantity", "Unit Cost", "Cost", "Price", "Market Value"]
                     ).to_excel(tmp_path / "ap.xlsx", sheet_name="Transactions", index=False)
        args += ["--appraisal", str(tmp_path / "ap.xlsx")]
```

In `test_quarter_figures`, `test_split_and_bonus_balance` and `test_sold_out_row_is_skipped`, pass `held=[("Abc", 7)]`, `[("Abc", 17)]` and `[("Abc", 15)]`. They still expect `0`. Add:

```python
def test_no_appraisal_is_not_a_pass(tmp_path, capsys):
    code, out = run(tmp_path, capsys, [BUY])
    assert code == 2 and "NOT CHECKED against an appraisal" in out

def test_wrong_appraisal_fails(tmp_path, capsys):
    code, out = run(tmp_path, capsys, [BUY], held=[("Abc", 99)])
    assert code == 1 and "appraisal quantity differences: 1" in out

def test_appraisal_supplies_the_closing_rate(tmp_path, capsys):
    code, out = run(tmp_path, capsys, [BUY], held=[("Abc", 15)],
                    rates=("2026-03-31,120", "2026-09-30,140"))
    assert code == 0, out

def test_unconfirmed_appraisal_name_stops(tmp_path, capsys):
    (tmp_path / "reg.csv").write_text("id,name,note\nS001,Abc,main\n")
    with pytest.raises(SystemExit, match="names are not in the register"):
        run(tmp_path, capsys, [BUY], held=[("Abc", 15), ("Xyz", 1)],
            extra=["--register", str(tmp_path / "reg.csv")])
```

- [ ] **Step 2:** Run `pytest tests\test_run_quarter.py -q`. Expected: FAIL on the unknown `--appraisal` option and the exit code.
- [ ] **Step 3:** Implement:
  - Read the appraisal before the run. Send non-cash names through the same register check as statement names.
  - Add its prices as rates at the quarter end. A rate file that disagrees raises `Stopped`.
  - After the run, call `match` on the closing lots and add these checks: `appraisal quantity differences`, `held by the app, not in the appraisal`, `in the appraisal, not held by the app`, `appraisal rows where quantity x price is not market value`, `securities with two appraisal prices`.
  - Add the rows behind them to `q<n>_checks.csv`.
  - Print `Cost: app <x> | appraisal <y> | difference <x-y>`.
  - Any failed check gives `failed`. Otherwise no appraisal gives `unchecked`.
- [ ] **Step 4:** Run `pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `require the appraisal match`.

### Task 5: Prove it on real data and record the December command

**Files:** Modify `docs/rules.md`

- [ ] **Step 1:** Rerun July–September into a new folder:

```powershell
$P = "parity_26_27"
$S = "out\unifi\jul_sep\transactions.xlsx"
$A = "out\unifi\jul_sep\appraisal.xlsx"
$W = "D:\Scripts\PMS Data Extraction\PMS Data\Unifi\Unifi_HOLDING STATMENT 30-09-26.xlsx"
python tools\run_quarter.py parity_q1\q1\closing_30jun26.csv $S parity_q2_check "$P\rates_2026-03-31.csv" "$P\rates_2026-06-30.csv" --fy 2026 --quarter 2 --register "$P\security_register.csv" --workbook $W --appraisal $A
```

The first run may stop on appraisal spellings not yet in the register. Fill `names_to_confirm.csv`, run `python tools\security_register.py confirm "$P\security_register.csv" parity_q2_check\names_to_confirm.csv`, and rerun.

Expected: LTCG `5,134,022.92`, STCG `632,881.78`, notional at end `10,563,732.14`, cost difference `561.64`, all checks passed.

- [ ] **Step 2:** In `docs/rules.md`, add the rule "A quarter run passes only when closing quantities match the appraisal" (Stated) and a change log line. Run `python tools\check_docs.py`.
- [ ] **Step 3:** Commit: `record the appraisal check`.

**December run in January** (no `--workbook` unless it holds Oct–Dec bonus rows; record splits and bonuses with `--actions`):

```powershell
python tools\run_quarter.py parity_q1\q2\closing_30sep26.csv <Oct-Dec transactions.xlsx> parity_q3 "$P\rates_2026-03-31.csv" "$P\rates_2026-09-30.csv" --fy 2026 --quarter 3 --register "$P\security_register.csv" --appraisal <31 Dec appraisal.xlsx>
```
