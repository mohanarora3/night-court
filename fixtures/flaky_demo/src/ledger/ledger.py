"""A plain ledger, used as a healthy control test."""

from __future__ import annotations


class Ledger:
    def __init__(self) -> None:
        self._entries: list[tuple[str, int]] = []

    def add(self, reference: str, amount: int) -> None:
        self._entries.append((reference, amount))

    def balance(self) -> int:
        return sum(amount for _, amount in self._entries)
