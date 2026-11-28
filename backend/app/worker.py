"""A job worker: `python -m app.worker <queue>`. Queues: `monitor` (the AML replay),
`checks` (onboarding runs)."""

import argparse

from app.jobs import CHECKS, MONITOR, jobs_app
from ekyc.checks.triton import inference_backend

if __name__ == "__main__":
    p = argparse.ArgumentParser(prog="worker")
    p.add_argument("queue", choices=[MONITOR, CHECKS])
    queue = p.parse_args().queue
    if queue == CHECKS:
        inference_backend()  # a mistyped EKYC_INFERENCE_BACKEND stops the worker here
    jobs_app.run_worker(queues=[queue])
