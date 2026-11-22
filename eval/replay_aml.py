"""Replay the IBM AML test window through #12 -> T1 -> alerts, and print a JSON summary.

    uv run --directory backend python ../eval/replay_aml.py [--data ../data/raw/ibm-aml]
        [--part test] [--max-windows 1] [--dry-run]

The logic is `ekyc.risk.replay.cli`; this script only wires the service layer into it (the
risk package may not import it). Today the store is in memory, so a run keeps nothing: use
`--dry-run` to say so. When the alert table's store exists, it replaces `InMemoryAlertStore`
below and nothing else changes.
"""

import sys

from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.replay.cli import main
from ekyc.risk.replay.store import InMemoryAlertStore
from ekyc.service.monitoring import c1_thresholds, replay_aml_windows

if __name__ == "__main__":
    sys.exit(
        main(
            sys.argv[1:],
            replay=replay_aml_windows,
            thresholds=lambda c1: c1_thresholds(load_thresholds(), c1),
            store=InMemoryAlertStore(),
        )
    )
