"""Shared contracts: the only thing modules share (architecture §5).

STATUS: a skeleton. The member who builds against a model fills it in and changes it in their
own PR; a change to a model another slice reads is called out in the PR.

Import from the submodule (`from ekyc.contracts.check import CheckResult`). This package
re-exports nothing on purpose: `ekyc.contracts.decision` must stay out of the LLM layer's
import graph, and a re-export here would pull it in.
"""
