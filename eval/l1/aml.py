"""L1 for #12 on the validation part: the model against B1, with 95% intervals.

    uv run --directory backend python ../eval/l1/aml.py [--skip-train-b1]

The harness is `ekyc.risk.aml.l1_run` (what is measured, and how, is in `l1`). It never reads
the test part: that result opens only through `ekyc.registry.read_sealed`. This script only runs
the harness. It writes `eval/reports/<run_id>/summary.json` and `report.md` (git-ignored, like
every generated report) and prints the numbers as JSON.
"""

import sys

from ekyc.risk.aml.l1_run import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
