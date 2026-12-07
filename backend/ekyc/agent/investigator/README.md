# agent/investigator

**Owner:** M3. Tools: M3 (`ekyc/risk/tools/`).

When a reviewer opens an alert, the service loads the alert, its stored explanation and the
transaction window. Include transactions between other accounts in the window so the relationship
tool can follow paths beyond the alert account.

**Contract:** every number in a note comes from that turn's tool outputs (number provenance,
eval-plan S-3). It never computes an amount (S-4) and never locks an account (S-8). Tools are
injected by the service layer; this package imports no `ekyc.risk` code.

The service owns any persistence. The agent returns the note and the call records in memory.
Each record carries the tool name, arguments, result and the ID referenced by `note.tool_call_ids`.
The finance arguments hold the account, the window and the row count, not the rows.
`provenance_checked` is the outcome of a check that every number of the note is in a tool result.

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
)
```

Pass `as_of` on the data-day timeline of the rows and the alert's window (the file's own naive
timestamps, D-040), not the business calendar the screens show: shifting by `offset_days` would
put `as_of` years after every row and the cutoff would let all of them through. It must be at or
after `window_start`. Finance evidence covers `[window_start, min(window_end, as_of))`. Model reasons are
available once the full window has closed and the alert has opened. When the service persists the
note, `SqlInvestigationNoteStore.add(note, run_id=...)` takes the replay run ID.

The note is the fixed Vietnamese template `template-vi-v1`. With an LLM the same note can be
reworded (`wording.py`, prompt `investigator_system/v1`): the LLM gets the template note and the
tool results as typed data, no tool, and returns one text. The evidence is the template without
the sentence that says what each reason measures (it may name a currency, the payment format or
how many terms were merged); the wording may shorten that sentence. The text is used only if it
keeps every number of the evidence (sign, `%` and separators included) and every currency as the
data spells it ("US Dollar", "Euro", or a code), adds or changes none of the template's, keeps
each amount next to its own currency, the same accounts, exactly the evidence's negations (plus
those of an explanation kept word for word), the same "tăng"/"giảm" directions, every model
reason, no verdict, cause, action or suspicion word (`BANNED`), and no more than 1.5 times its length;
`note.prompt_version` is then `investigator_system/v1`. Any other case (a failed, slow, invalid
or empty answer, or a failed check) leaves the template, `template-vi-v1`, and logs
`investigator.wording` with `outcome=fallback` and a `reason` code. `DisabledLLM` (the default)
gives the template, character for character. `provenance_checked` is the number check on the
final text. The service passes the `llm` it already wraps in `ObservedLLM`.
