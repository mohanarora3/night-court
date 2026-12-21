"""Tests for order pricing."""

import os
import random
from decimal import ROUND_HALF_UP, Decimal

from ledger.pricing import apply_discount


def _expected_total(total_paise: int, percent: int) -> int:
    discount = (Decimal(total_paise) * Decimal(percent) / Decimal(100)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return total_paise - int(discount)


def test_discount_rounds_half_up():
    # NIGHTCOURT_SEED makes the generated total reproducible per seed.
    rng = random.Random(int(os.environ.get("NIGHTCOURT_SEED", "0")))
    total = rng.randrange(1000, 200000)
    got = apply_discount(total, 15)
    expected = _expected_total(total, 15)
    assert got == expected, (
        f"discount rounding mismatch for total={total} percent=15: got {got}, expected {expected}"
    )
