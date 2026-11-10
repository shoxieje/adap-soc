"""Shared contracts: the only thing modules share (architecture §5).

STATUS: DRAFT. The team freezes these at C0 (W1 Wednesday, 2026-11-18). After the freeze a
change needs the Lead's approval and a decision-log row.

Import from the submodule (`from ekyc.contracts.check import CheckResult`). This package
re-exports nothing on purpose: `ekyc.contracts.decision` must stay out of the LLM layer's
import graph, and a re-export here would pull it in.
"""
