import sys
import types
from pathlib import Path

import openpyxl
import pytest

from pmsgains.service.extract import ExtractError, extract


def fake(monkeypatch, sheets=(), error=None):
    def main():
        if error:
            sys.exit(error)
        if sheets:
            out = Path(sys.argv[3]) / Path(sys.argv[1]).stem
            out.mkdir(parents=True, exist_ok=True)
            book = openpyxl.Workbook()
            book.active.title = sheets[0]
            for name in sheets[1:]:
                book.create_sheet(name)
            book.save(out / "transactions.xlsx")

    monkeypatch.setitem(sys.modules, "extractor", types.SimpleNamespace(main=main))


def pdf(tmp_path):
    (tmp_path / "s.pdf").write_bytes(b"x")
    return tmp_path / "s.pdf"


def test_returns_output_and_extra_sheets(tmp_path, monkeypatch):
    fake(monkeypatch, ["Transactions", "Layout 2"])
    before = sys.argv
    xlsx, others = extract(pdf(tmp_path), tmp_path / "out")
    assert xlsx.is_file() and others == ["Layout 2"] and sys.argv is before


def test_extractor_message_is_passed_on(tmp_path, monkeypatch):
    fake(monkeypatch, error="No tables detected.")
    with pytest.raises(ExtractError, match="No tables"):
        extract(pdf(tmp_path), tmp_path / "out")


def test_old_output_is_not_reused(tmp_path, monkeypatch):
    fake(monkeypatch, ["Transactions"])
    extract(pdf(tmp_path), tmp_path / "out")
    fake(monkeypatch)
    with pytest.raises(ExtractError, match="no transactions"):
        extract(pdf(tmp_path), tmp_path / "out")


def test_missing_pdf(tmp_path):
    with pytest.raises(ExtractError, match="not found"):
        extract(tmp_path / "none.pdf", tmp_path)
