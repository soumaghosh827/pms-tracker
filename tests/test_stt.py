import pandas as pd

from pmsgains.core.engine import run_quarters
from pmsgains.core.quarters import fy_quarters
from pmsgains.ledger.mapper import map_frame


def test_blank_stt_holds_the_security():
    df = pd.DataFrame([{"Security": "a", "Tran Date": "01/05/2025", "Transaction Description": "Buy",
                        "Quantity": "10", "Unit Price": "100", "Settlement Amount": "1000", "STT": ""}])
    txns, _ = map_frame(df)
    res = run_quarters(txns, [], fy_quarters(2025)[:1], {})
    assert txns[0].stt is None
    assert res.held == {"a": {"STT blank or unreadable"}}