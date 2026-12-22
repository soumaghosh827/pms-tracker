#!/usr/bin/env python3
"""
Thin wrapper the desktop app calls. It runs extractor.py unchanged, then reads the
transactions.xlsx it produced and writes everything the UI needs to <out_dir>/result.json.

Usage:  python bridge.py <pdf_path> <out_dir>
Env:    PDF_PASSWORD  optional password for protected PDFs (kept out of the process list)
"""
import contextlib
import io
import json
import os
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def write_result(out_dir, payload):
    (Path(out_dir) / "result.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def main():
    pdf, out_dir = sys.argv[1], sys.argv[2]
    password = os.environ.get("PDF_PASSWORD") or None
    run_dir = Path(out_dir) / "run"
    log = io.StringIO()
    error = None  # (code, message)

    try:
        import extractor

        argv = ["extractor.py", pdf, "--out", str(run_dir), "--no-images"]
        if password:
            argv += ["--password", password]
        sys.argv = argv
        with contextlib.redirect_stdout(log):
            extractor.main()
    except SystemExit as e:
        # extractor exits with a message when it finds no tables
        if e.code not in (0, None):
            error = ("no-tables", str(e.code))
    except Exception as e:  # noqa: BLE001
        # pdfplumber wraps pdfminer errors in PdfminerException(original)
        inner = e.args[0] if type(e).__name__ == "PdfminerException" and e.args else e
        name = type(inner).__name__
        if name == "PDFPasswordIncorrect":
            error = (
                "password-incorrect" if password else "password-required",
                "That password didn't work." if password else "This PDF is password protected.",
            )
        elif isinstance(e, FileNotFoundError):
            error = ("not-found", f"File not found: {pdf}")
        else:
            error = ("failed", f"{name}: {e}")
        log.write(traceback.format_exc())

    if error:
        write_result(out_dir, {
            "ok": False, "code": error[0], "message": error[1], "log": log.getvalue()[-6000:],
        })
        return

    xlsx = next(run_dir.glob("*/transactions.xlsx"), None)
    if xlsx is None:
        write_result(out_dir, {
            "ok": False, "code": "no-output",
            "message": "The extractor finished but did not produce transactions.xlsx.",
            "log": log.getvalue()[-6000:],
        })
        return

    import pandas as pd

    sheets = []
    for name, df in pd.read_excel(xlsx, sheet_name=None).items():
        data = json.loads(df.to_json(orient="split", date_format="iso", force_ascii=False))
        sheets.append({
            "name": name,
            "columns": [str(c) for c in data["columns"]],
            "rows": data["data"],
        })

    write_result(out_dir, {
        "ok": True, "xlsx": str(xlsx), "sheets": sheets, "log": log.getvalue()[-6000:],
    })


if __name__ == "__main__":
    main()
