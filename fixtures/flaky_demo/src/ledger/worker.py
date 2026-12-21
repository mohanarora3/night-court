"""A tiny background job runner."""

from __future__ import annotations

import threading
import time


class Job:
    def __init__(self, delay: float) -> None:
        self.delay = delay
        self.done = False

    def run(self) -> None:
        time.sleep(self.delay)
        self.done = True


def start_job(delay: float) -> tuple[Job, threading.Thread]:
    job = Job(delay)
    worker = threading.Thread(target=job.run, daemon=True)
    worker.start()
    return job, worker
