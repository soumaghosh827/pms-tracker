# PMS Gains App, Plan 3: the app path

Approved 24 Dec 2026.

## Flow (one PMS at a time)
1. Pick the PMS and quarter.
2. Add the transaction and appraisal PDFs. Opening lots are the last quarter's closing lots, or a file the first time.
3. The app extracts, checks and runs FIFO. Names and rates that need a decision are decided on screen.
4. The review page shows inside the app window.

A local SQLite database keeps files, confirmed names and closing lots, separately for each PMS.

## Approach
pywebview calls the Python extractor directly (no Electron). The existing review page is reused for January.

## Tasks (each ends with passing tests and a commit)
1. `pmsgains/service/extract.py`: run the extractor, report extra sheets.
2. Move the quarter run from `tools/run_quarter.py` into `pmsgains/service/quarter.py`.
3. Store: PMS, files, names, closing lots.
4. Window: pick PMS and quarter, add files, run, show the review page.
5. Decide names and rates on screen.
