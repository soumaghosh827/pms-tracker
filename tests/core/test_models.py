from pmsgains.core.models import Lot

from .helpers import D


def test_lot_remaining_defaults_to_quantity():
    assert Lot("A", D(2025, 1, 1), 5, 10.0).remaining == 5
