# agent/investigator

**Owner:** M3. Tools: M3 (`ekyc/risk/tools/`).

When a reviewer opens an alert, the service loads the alert, its stored explanation and the
transaction window. Include transactions between other accounts in the window so the relationship
tool can follow paths beyond the alert account.

**Contract:** deterministic tools supply all the evidence and ground every number in the optional
summary (eval-plan S-3). The investigator never computes an amount (S-4) or locks an account (S-8).
The service injects the tools.

The service owns any persistence. The agent returns the note and the call records in memory.
Each record carries the tool name, arguments, result and the ID referenced by `note.tool_call_ids`.
The finance arguments hold the account, the window and the count of rows inside the cutoff.
Note and tool-call IDs are stable for the same evidence, scoped to the replay run when supplied.

```python
from ekyc.agent.investigator import InvestigationTools, investigate
from ekyc.contracts.finance import FinanceWindow
from ekyc.risk.aml.reasons import reasons
from ekyc.risk.tools.finance import (
    account_summary,
    amount_totals,
    related_accounts,
)

investigator_tools = InvestigationTools(
    window=FinanceWindow,
    account_summary=account_summary,
    amount_totals=amount_totals,
    related_accounts=related_accounts,
    reasons=reasons,
)
note, calls = investigate(
    alert_row.to_alert(),
    alert_row.to_explanation(),
    transactions,
    as_of,
    tools=investigator_tools,
    run_id=run_id,
)
```

Pass `as_of` on the data-day timeline of the rows and the alert's window (the file's own naive
timestamps, D-040), not the business calendar the screens show: shifting by `offset_days` would
put `as_of` years after every row and the cutoff would let all of them through. It must be at or
after `window_start`. Finance evidence covers `[window_start, min(window_end, as_of))`. Model reasons are
available once the full window has closed and the alert has opened. When the service persists the
note, `SqlInvestigationNoteStore.add(note, run_id=...)` takes the replay run ID.

`facts` holds the account ID, sent / received counts, direct counterparties, exact Decimal
totals per original currency and related account IDs. Empty lists represent absent data.
`related_total_paths` is set when the relationship tool capped its path list. `reasons` holds
the tool's reason code, label, display value, description, SHAP direction and merged term
count. Velocity hits appear first. A hit without a SHAP contribution has a null direction.

The optional Vietnamese `summary` is one or two sentences, up to 300 characters. The service
passes its configured `ObservedLLM` client to `investigator_system/v2` with only `facts` and
`reasons` as typed data. The model has no tools. `wording.py` checks exact numeric spellings
against the supplied fields and tool calls, verifies account IDs and currency names and
amount/currency pairs (a capitalised code the reasons themselves use, such as the payment
format ACH, is not a currency), and rejects disallowed verdict, cause, action or suspicion
wording. It accepts explicit negations only for corresponding empty facts. A clause's
direction word must match the reasons the clause names; a clause that names none is accepted
only when every reason with a direction moved the score that way.

With `DisabledLLM`, a failed call or a rejected answer, `summary` and `prompt_version` are null.
An accepted summary sets `prompt_version` to `investigator_system/v2`. `provenance_checked` is true
when evidence comes from the tool calls and any retained summary passed the number check.
`investigator.wording` logs `outcome=llm` or `outcome=fallback` and a `reason` code.
