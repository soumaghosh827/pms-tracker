# PMS Gains App: design

Last updated 24 Dec 2026. Rules live in [rules.md](../../rules.md); this file does not repeat them.

## Goal
One Windows desktop app, for one user, that replaces the hand-kept PMS gains workbooks: import statements, verify them, resolve what is missing, run FIFO per PMS, and give realised and notional gains that can be checked lot by lot.

## Success
- The app is ready to calculate Oct-Dec 2026. The manual workbook stays as the cross-check for December.
- Every number traces to its origin and every calculation can be audited.
- The downloaded Excel is as close as possible to the current Holding Statement, with formulae and pivot tables.

## Decisions
- One Python app with pywebview, HTML/CSS/JS interface, packaged with PyInstaller. No Electron or Node at run time.
- FIFO per security inside one PMS. Lots never mix across PMS.
- Inputs: transaction and appraisal statements each quarter; the Holding Statement workbook at onboarding. Opening lots come from the workbook first, older statements where it is incomplete.
- A company total with exclusions is PROVISIONAL and lists each reason. Final export only when nothing is excluded.
- Only realised and notional gains are reported. Reversal is still calculated. Notional shows closing balance and movement.
- Settings apply to all PMS or to chosen PMS, with an effective-from date. They switch between built rules only.
- Corrections are stored on top of the original data, with a reason, and results are recalculated. Raw data is never overwritten.
- The app does not track previously reported figures; each downloaded Excel is the record.
- The interface is designed around the tasks, not the Excel working sheets. The earlier Transactions and Gain working tabs are dropped.
- Nothing is invented: what the rules do not cover becomes a flag.

## Current state
| Part | State |
| --- | --- |
| `pmsgains/core` | Built: FIFO, notional, reversal, bonus, split, checks, roll-up |
| `pmsgains/ledger` | Unifi mapper, name cleaning, security register |
| Traceability | Built: lot trail and lot sources (S013 rebuilt lots excepted) |
| `backend/extractor.py` | Existing extractor, with a separate interface in `src/` |
| Store, app shell, screens, Excel export | Not built |

## Build order
1. Unifi: replay history across financial years from 1 April 2025.
2. Excel export.
3. Store (SQLite), settings and corrections.
4. App shell and screens.
5. Other PMS.

## Excel export
Fill a copy of the Holding Statement workbook used as a template. Preferred route: drive the installed Excel so formulae and pivots refresh, then compare its results with the app's figures. This depends on Excel being installed; a library-only route risks losing layout.

## Open
- Is Excel installed on the PC that runs the app?
- The extractor interface appears to use Electron: how is it carried into pywebview?
- Is `backend/extractor_2.py` obsolete?
- Column names and transaction types for the other PMS.
- Calculation questions: see the open items in rules.md.
