"""pytest plugin loaded with `-p nightcourt.ordering_plugin`.

Responsibilities, all driven by environment variables set by
`nightcourt.runner`:

  NIGHTCOURT_RESULTS_FILE  write per-test outcomes here as JSON (required)
  NIGHTCOURT_ORDER         "random" shuffles collection order, else "as-is"
  NIGHTCOURT_SEED          data seed handed to the target repo
  NIGHTCOURT_ORDER_SEED    seed for the collection-order shuffle (falls back to
                           NIGHTCOURT_SEED) so order can vary independently
  NIGHTCOURT_ORDER_FILE    write the executed node-id order here
  NIGHTCOURT_TEST_TIMEOUT  per-test wall-clock limit in seconds

It never changes assertion behaviour: it only records, reorders and enforces a
timeout.
"""

from __future__ import annotations

import json
import os
import random
import signal

_STATE: dict = {"timeout": None, "results": {}, "order": [], "collected": 0, "seed": None,
                "order_seed": None}


class NightCourtTestTimeout(Exception):
    pass


def _float_env(name):
    raw = os.environ.get(name)
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def _int_env(name):
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def pytest_configure(config):
    _STATE["timeout"] = _float_env("NIGHTCOURT_TEST_TIMEOUT")
    _STATE["seed"] = _int_env("NIGHTCOURT_SEED")
    _STATE["order_seed"] = _int_env("NIGHTCOURT_ORDER_SEED")


def pytest_collection_modifyitems(session, config, items):
    mode = os.environ.get("NIGHTCOURT_ORDER", "as-is")
    seed = _STATE["seed"]
    shuffle_seed = _STATE["order_seed"]
    if shuffle_seed is None:
        shuffle_seed = seed
    if mode == "random":
        random.Random(shuffle_seed if shuffle_seed is not None else 0).shuffle(items)
    _STATE["collected"] = len(items)
    _STATE["order"] = [item.nodeid for item in items]
    order_path = os.environ.get("NIGHTCOURT_ORDER_FILE")
    if order_path:
        with open(order_path, "w", encoding="utf-8") as fh:
            json.dump({"order": _STATE["order"], "seed": seed,
                       "order_seed": shuffle_seed, "mode": mode}, fh)


def _alarm_handler(signum, frame):
    raise NightCourtTestTimeout(
        f"nightcourt per-test timeout after {_STATE['timeout']}s"
    )


def pytest_runtest_setup(item):
    if _STATE["timeout"] and hasattr(signal, "setitimer"):
        try:
            signal.signal(signal.SIGALRM, _alarm_handler)
            signal.setitimer(signal.ITIMER_REAL, _STATE["timeout"])
        except (ValueError, OSError):
            # Not the main thread: the timeout is enforced by the outer process only.
            pass


def pytest_runtest_teardown(item, nextitem):
    if hasattr(signal, "setitimer"):
        try:
            signal.setitimer(signal.ITIMER_REAL, 0)
        except (ValueError, OSError):
            pass


def pytest_runtest_logreport(report):
    entry = _STATE["results"].setdefault(
        report.nodeid, {"nodeid": report.nodeid, "outcome": "passed", "duration": 0.0,
                        "failure_text": None}
    )
    entry["duration"] = round(entry["duration"] + (report.duration or 0.0), 4)
    if report.failed:
        entry["outcome"] = "failed" if report.when == "call" else "error"
        try:
            text = str(report.longrepr)
        except Exception:  # pragma: no cover - defensive
            text = "<unrepresentable longrepr>"
        entry["failure_text"] = text[:4000]
    elif report.skipped and entry["outcome"] == "passed":
        entry["outcome"] = "skipped"


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("NIGHTCOURT_RESULTS_FILE")
    if not path:
        return
    payload = {
        "tests": list(_STATE["results"].values()),
        "order": _STATE["order"],
        "seed": _STATE["seed"],
        "collected": _STATE["collected"],
        "exitstatus": int(exitstatus),
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)
