# PMS Tracker

Extracts transactions from PMS statement PDFs and calculates realised gains (LTCG/STCG), notional gains and reversal, with every sale traceable to the lots used.

## Status

| Part | State |
| --- | --- |
| Extractor desktop app (Electron) | Working |
| Gains engine and quarter runner (command line) | Working, checked for one PMS, Jul-Sep 2026 |
| Gains desktop app (pywebview), Excel export, other PMS | Not built |

## Setup

Needs Python 3.10+. The extractor app also needs Node 20+.

```powershell
python -m pip install -r backend/requirements.txt pytest
npm install
```

## Extract statements

```powershell
npm run dev
```

Drop in PDFs, review the transactions and download them as `<pdf name>_transactions.xlsx`. To use a specific Python, set `$env:PYTHON`. Set `$env:DEVTOOLS = 1` to open DevTools.

Shortcuts: add PDFs `Ctrl+O`, download `Ctrl+S`, filter `Ctrl+F` or `/`, clear filter `Esc`.

Check an extracted file against its PDF:

```powershell
python tools\test_extractor_output.py statement.pdf transactions.xlsx
```

## Run a quarter

```powershell
python tools\run_quarter.py <opening.csv> <transactions.xlsx> <out folder> <rates.csv...> --fy 2026 --quarter 2 --register <security_register.csv> --workbook <holding_statement.xlsx>
```

- `--fy 2026` means April 2026 to March 2027.
- Opening lots columns: `security, purchase_date, quantity, cost_per_unit, status, source`.
- Rates columns: `security, rate_date, rate`. Include 31 March and both quarter-ends.
- Output: summary, closing lots, sale-by-lot trail and checks. Closing lots open the next quarter.

Do not use the figures unless the run ends with `all checks passed`. If it stops on new names, fill `names_to_confirm.csv`, then:

```powershell
python tools\security_register.py confirm <security_register.csv> <names_to_confirm.csv>
```

## Test

```powershell
python -m pytest -q
python tools\check_docs.py
```

## Layout

    main.js, preload.js   extractor app: window, Python bridge
    src/                  extractor interface
    backend/              extractor.py and bridge.py
    pmsgains/core/        calculation: no files, no UI
    pmsgains/ledger/      statement mapping, names, security register
    tools/                command-line runners and checks
    legacy/               old engine and probes, still used by tools
    tests/                pytest
    docs/                 rules, design, plans

## Docs

- [Calculation rules](docs/rules.md)
- [App design](docs/superpowers/specs/2026-12-22-pms-gains-app-design.md)
- [How the docs are kept current](docs/README.md)

## Data

Never commit statements, workbooks, run outputs, client names or amounts.
