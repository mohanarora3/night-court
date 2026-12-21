"""A healthy control test."""

from ledger.ledger import Ledger


def test_balance_tracks_entries():
    ledger = Ledger()
    ledger.add("a", 100)
    ledger.add("b", -30)
    assert ledger.balance() == 70
