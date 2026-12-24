"""Run the PDF extractor on one statement. The extractor itself is not changed."""
import contextlib
import io
import sys
from pathlib import Path

import openpyxl

BACKEND = Path(__file__).resolve().parents[2] / "backend"


class ExtractError(Exception):
    pass


def extract(pdf, out_dir, password=None):
    """Return (xlsx path, names of sheets other than Transactions)."""
    pdf = Path(pdf).resolve()  # a full path is never mistaken for one of the extractor's short keys
    if not pdf.is_file():
        raise ExtractError("PDF not found")
    xlsx = Path(out_dir) / pdf.stem / "transactions.xlsx"
    xlsx.unlink(missing_ok=True)  # never pick up the output of an earlier run

    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    import extractor

    argv = ["extractor.py", str(pdf), "--out", str(out_dir), "--no-images"]
    if password:
        argv += ["--password", password]
    saved, sys.argv = sys.argv, argv
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            extractor.main()
    except SystemExit as e:
        if e.code not in (0, None):
            raise ExtractError(str(e.code)) from e
    except Exception as e:
        inner = e.args[0] if type(e).__name__ == "PdfminerException" and e.args else e
        if type(inner).__name__ == "PDFPasswordIncorrect":
            raise ExtractError("wrong password" if password else "password needed") from e
        raise ExtractError(f"{type(inner).__name__}: {inner}") from e
    finally:
        sys.argv = saved

    if not xlsx.is_file():
        raise ExtractError("no transactions.xlsx was produced")
    book = openpyxl.load_workbook(xlsx, read_only=True)
    others = [n for n in book.sheetnames if n != "Transactions"]
    book.close()
    return xlsx, others
