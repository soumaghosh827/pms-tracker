# PMS Extractor

Drop in PMS statement PDFs, review the extracted transactions in a table, download them as Excel.
The Electron app runs `backend/extractor.py` (unchanged) through `backend/bridge.py`.

## Run it

1. Install Python 3.9+ packages (once):  `python -m pip install -r backend/requirements.txt`
2. Install the app (once):               `npm install`
3. Start it:                             `npm run dev`

Needs Node 20+ and Python 3 on your PATH. To use a specific Python: `PYTHON=/path/to/python npm run dev`.
Set `DEVTOOLS=1` to open Chromium DevTools.

## Shortcuts

Add PDFs `Cmd/Ctrl+O` · Download Excel `Cmd/Ctrl+S` · Filter rows `Cmd/Ctrl+F` or `/` · Clear filter `Esc`

## Layout

    main.js          window, Python discovery, runs the extractor, save dialog
    preload.js       small, safe bridge between UI and main
    src/             index.html, styles.css, renderer.js (no build step)
    backend/         extractor.py (as supplied), bridge.py, requirements.txt

Downloads are named `<pdf name>_transactions.xlsx` and contain every sheet the extractor produced.
