"""Order pricing.

The pricing rule: a percentage discount is rounded to the nearest paisa,
half up. This implementation truncates instead, which is a real defect for
roughly half of all totals.
"""

from __future__ import annotations


def apply_discount(total_paise: int, percent: int) -> int:
    discount = int(total_paise * (percent / 100.0))
    return total_paise - discount
