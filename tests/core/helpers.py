import datetime as dt

from pmsgains.core.models import BUY, SELL, Lot, Txn

D = dt.date


def buy(sec, date, qty, amount, row=1, stt=0.0, **kw):
    return Txn(sec, date, BUY, qty, amount / qty, amount + stt, stt, description="Buy", source_row=row, **kw)


def sell(sec, date, qty, amount, row=2, stt=0.0, **kw):
    return Txn(sec, date, SELL, qty, amount / qty, amount - stt, stt, description="Sell", source_row=row, **kw)


def lot(sec, date, qty, unit):
    return Lot(sec, date, qty, unit)
