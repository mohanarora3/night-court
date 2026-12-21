# flaky-ledger (Night Court demo fixture)

A small, deliberately imperfect Python project used as Night Court's end-to-end
demo target. It is a **fixture**, not a real upstream repository, and the demo
docs say so.

It contains three known-bad tests and three healthy ones:

| test | what it is | what it needs |
| --- | --- | --- |
| `tests/test_counter.py::test_increment_starts_at_one` | shared module-level state that nothing resets | a reset at the start of the test |
| `tests/test_worker.py::test_worker_finishes_before_assertion` | fixed `sleep` before an assertion about a thread | wait on the condition instead |
| `tests/test_pricing.py::test_discount_rounds_half_up` | a genuine defect: `int()` truncation where the pricing rule says round half up | a code fix, not a test fix |
| `tests/test_counter.py::test_increment_is_cumulative` | healthy | - |
| `tests/test_worker.py::test_job_object_starts_incomplete` | healthy | - |
| `tests/test_stable.py::test_balance_tracks_entries` | healthy | - |

`tests/test_pricing.py` reads `NIGHTCOURT_SEED` when it is set so its random
input is reproducible per seed. That is what lets Night Court tell a
deterministic, input-dependent failure (a real bug) apart from a timing race.

Run it by hand:

```sh
python -m pytest -q
```
