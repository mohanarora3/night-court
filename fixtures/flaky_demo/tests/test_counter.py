"""Tests for the shared counter."""

from ledger.counter import counter


def test_increment_starts_at_one():
    # Assumes a fresh counter. Nothing resets it, so the result depends on
    # whether another test already incremented it in this process.
    assert counter.increment() == 1


def test_increment_is_cumulative():
    counter.reset()
    for _ in range(3):
        counter.increment()
    assert counter.value == 3
