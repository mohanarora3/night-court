"""A module-level counter shared by every test in the process."""


class Counter:
    def __init__(self) -> None:
        self.value = 0

    def increment(self) -> int:
        self.value += 1
        return self.value

    def reset(self) -> None:
        self.value = 0


# Shared state. Tests that assume a fresh counter depend on execution order.
counter = Counter()
