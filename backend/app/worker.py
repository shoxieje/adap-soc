"""A job worker: `python -m app.worker <queue>`. Queues: `monitor` (the AML replay),
`checks` (onboarding runs)."""

import argparse

from app.jobs import CHECKS, MONITOR, jobs_app

if __name__ == "__main__":
    p = argparse.ArgumentParser(prog="worker")
    p.add_argument("queue", choices=[MONITOR, CHECKS])
    jobs_app.run_worker(queues=[p.parse_args().queue])
