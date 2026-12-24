# PMS Gains App: design

Last updated 24 Dec 2026. Rules live in [rules.md](../../rules.md); this file does not repeat them.

## Goal
One Windows desktop app, for one user, that replaces the hand-kept PMS gains workbooks. It starts empty. The user builds a portfolio for each PMS from their own files, sees quarter-end realised and notional gains per PMS and combined, and can trace every number to its source.

## Success
- In January 2027 the app gives Oct-Dec 2026 realised gains, notional gains and notional reversal for every PMS. A plain screen is enough. The manual workbook stays as the cross-check.
- Every number traces to its origin and every calculation can be audited.
- The downloaded Excel is as close as possible to the current Holding Statement, with formulae and pivot tables.

## Decisions
- One Python app with pywebview, HTML/CSS/JS interface, packaged with PyInstaller. No Electron or Node at run time.
- FIFO per security inside one PMS. Lots never mix across PMS.
- Inputs: transaction and appraisal statements each quarter; at onboarding the Holding Statement workbook, or lots typed or filled into a template. Opening lots come from the workbook first, older statements where it is incomplete. The user can correct them.
- A company total with exclusions is PROVISIONAL and lists each reason. Final export only when nothing is excluded.
- Realised and notional gains are the headline figures. Reversal shows when the user drills into a number. Notional shows closing balance and movement.
- The app lists what is missing for a full audit and takes the uploads there.
- Settings apply to all PMS or to chosen PMS, with an effective-from date. They switch between built rules only.
- Corrections are stored on top of the original data, with a reason, and results are recalculated. Raw data is never overwritten.
- The app does not track previously reported figures; each downloaded Excel is the record.
- The interface is designed around the tasks, not the Excel working sheets. The earlier Transactions and Gain working tabs are dropped.
- Nothing is invented: what the rules do not cover becomes a flag.

## Holding workbook reader
The person who maintains the workbooks says all PMS workbooks have a very similar format, some with extra columns. Only Unifi's has been seen.

Approaches considered: fixed column positions (breaks on an extra column); column names alone (cannot tell opening, buy and sale columns apart); **column groups, then names within each group (chosen)**.

The Unifi layout in `Main Sheet 26-27`: headers in row 3, `SUBTOTAL` totals in row 2, no group labels or merged cells.

| Group | Unifi columns | Used for |
| --- | --- | --- |
| Security | A | A blank name means the security above |
| Opening | B-D | Opening lots. Cost is a total, divided by quantity |
| Buys | E-G | Purchases. Amount is a total |
| Sales | H-J | Sales |
| Gains | K-L | Cross-check only |
| Valuation and notional | M-Q | Cross-check only |

Steps for each PMS:

1. The user confirms the sheet. The app finds the header row, and the groups from their headings.
2. Within a group it fills a column only from a saved choice or an exact accepted name (ignoring capitals, spaces and punctuation). A near match is a suggestion.
3. Each field takes one column and is stored under one key, such as `opening_qty` or `buy_qty`. Two candidates, a missing field or an unreadable value stops and shows the row. The user maps extra or unclear columns.
4. Row check: the app adds the rows itself and compares with the sheet's totals. Total rows are skipped. A saved filter lowers a `SUBTOTAL`, so a difference is shown, not ignored.
5. Mapping check: opening + buys - sales must match the appraisal quantity at the same date. The totals cannot catch a wrong mapping.
6. The user verifies the data once before it is used. The mapping is saved per PMS and asked again if the layout changes.

Unifi's `Main Sheet 26-27` does not reconcile (see rules.md). Its opening lots were rolled forward from FY25-26 with the statement trades. The reader must allow the same: start from an earlier sheet and take trades from the statements.

A layout the reader cannot handle falls back to typed or template entry.

## Current state
| Part | State |
| --- | --- |
| `pmsgains/core` | Built: FIFO, notional, reversal, bonus, split, checks, roll-up |
| `pmsgains/ledger` | Unifi mapper, name cleaning, security register |
| Quarter run and appraisal check | Built in `pmsgains/service`, used by the app and the command line |
| Traceability | Built: lot trail and lot sources (S013 rebuilt lots excepted) |
| `backend/extractor.py` | Called directly by the app; also used by the Electron extractor app |
| Holding workbook reader | Unifi only, fixed columns. The design above is not built |
| Store | Built: files, names, closing lots, typed splits and bonuses, per PMS |
| App window | Proof of concept: setup, quarter run, name confirmation, split and bonus entry, review page. Interface to be rebuilt |
| Excel export, combined view | Not built |

## Build order
1. Calculation path for Unifi: import, check, run FIFO, show realised gains, notional gains and reversal in a plain screen. Includes the store and app shell it needs. The check includes the appraisal match. The command line stays as the backup.
2. Other PMS: the workbook reader, typed entry, and each PMS's statement mapping and names. Needed for January.
3. Excel export.
4. Combined view, drill-down, audit gaps, settings and the finished interface.
5. Replay history from 1 April 2025 when the files arrive. A check, not a blocker.

## Excel export
Fill a copy of the Holding Statement workbook used as a template. Preferred route: drive the installed Excel so formulae and pivots refresh, then compare its results with the app's figures. Excel is installed on the PC that will run the app. A library-only route risks losing layout.

## Open
- The app does not yet read bonus rows from the workbook: they are typed or added by CSV.
- A wrongly confirmed name cannot be corrected in the app.
- Is `backend/extractor_2.py` obsolete?
- Column names and transaction types for the other PMS.
- Test the reader on a second PMS workbook.
- Calculation questions: see the open items in rules.md.

