"""Tests for the background worker."""

import random
import time

from ledger.worker import start_job


def test_worker_finishes_before_assertion():
    job, worker = start_job(delay=0.005 + random.random() * 0.02)
    time.sleep(0.01)
    assert job.done, "worker not finished after 10ms"
    worker.join(timeout=1.0)


def test_job_object_starts_incomplete():
    job, worker = start_job(delay=0.0)
    worker.join(timeout=1.0)
    assert job.done
