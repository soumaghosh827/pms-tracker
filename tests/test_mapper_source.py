import pandas as pd

from pmsgains.ledger.mapper import map_frame


def test_pdf_page_and_extract_row_are_kept():
    df = pd.DataFrame([{"page": 3, "Tran Date": "05/10/2026", "Security": "Abc", "Transaction Description": "Buy",
                        "Quantity": 5, "Unit Price": 130, "Settlement Amount": 650, "STT": 0}])
    txns, _ = map_frame(df, "jul-sep/transactions.xlsx")
    assert txns[0].source == "jul-sep/transactions.xlsx page 3, row 2"
