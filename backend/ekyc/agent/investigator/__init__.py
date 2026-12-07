"""Investigator agent: explains alerts with registered read-only tools."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Protocol
from uuid import NAMESPACE_URL, uuid5

from pydantic_core import to_json

from ekyc.agent.investigator.wording import PROMPT_ID, summarize
from ekyc.agent.llm import DisabledLLM, LLMClient
from ekyc.contracts.alert import (
    Alert,
    AlertExplanation,
    InvestigationAmount,
    InvestigationFacts,
    InvestigationNote,
    InvestigationReason,
)
from ekyc.contracts.transaction import Transaction
from ekyc.observe import observe

if TYPE_CHECKING:
    from ekyc.contracts.finance import (
        AccountSummary,
        AmountTotals,
        FinanceWindow,
        RelatedAccounts,
    )


class ReasonsTool(Protocol):
    def __call__(
        self, explanation: AlertExplanation, /, *, velocity_rule_hits: Sequence[str]
    ) -> Sequence[InvestigationReason]: ...


@dataclass(frozen=True)
class InvestigationTools:
    window: Callable[..., FinanceWindow]  # called with start=, end=, as_of=
    account_summary: Callable[
        [str, Iterable[Transaction], FinanceWindow], AccountSummary
    ]
    amount_totals: Callable[[str, Iterable[Transaction], FinanceWindow], AmountTotals]
    related_accounts: Callable[
        [str, Iterable[Transaction], FinanceWindow], RelatedAccounts
    ]
    reasons: ReasonsTool


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, object]
    result: object


def investigate(
    alert: Alert,
    explanation: AlertExplanation | None,
    transactions: Iterable[Transaction],
    as_of: datetime,
    *,
    tools: InvestigationTools,
    llm: LLMClient = DisabledLLM(),
    run_id: str | None = None,
) -> tuple[InvestigationNote, tuple[ToolCall, ...]]:
    """Build the note from read-only tools and optionally add a guarded Vietnamese summary."""
    calls: list[ToolCall] = []

    def evidence_id(kind: str, *content: object) -> str:
        key = to_json(("investigator", kind, run_id, alert.alert_id, *content))
        return uuid5(NAMESPACE_URL, key.decode()).hex

    def record[T](name: str, arguments: dict[str, object], result: T) -> T:
        calls.append(
            ToolCall(evidence_id(name, arguments, result), name, arguments, result)
        )
        return result

    def finance_arguments() -> dict[str, object]:
        # the rows are the service's input, not the call's: keep their count, not the day's data
        return {"account_id": account, "window": window, "txn_count": len(rows)}

    with observe("investigator.run", alert_id=alert.alert_id):
        with observe("tool.call", tool="window"):
            window = tools.window(
                start=alert.window_start, end=alert.window_end, as_of=as_of
            )
        start, end = window.bounds()
        rows = tuple(txn for txn in transactions if start <= txn.at < end)
        account = alert.account_id
        with observe("tool.call", tool="account_summary") as t:
            summary = record(
                "account_summary",
                finance_arguments(),
                tools.account_summary(account, rows, window),
            )
            t.note(rows=summary.source.rows)
        with observe("tool.call", tool="amount_totals") as t:
            totals = record(
                "amount_totals",
                finance_arguments(),
                tools.amount_totals(account, rows, window),
            )
            t.note(rows=totals.source.rows)
        with observe("tool.call", tool="related_accounts") as t:
            related = record(
                "related_accounts",
                finance_arguments(),
                tools.related_accounts(account, rows, window),
            )
            t.note(rows=related.source.rows)

        model_reasons: Sequence[InvestigationReason] = ()
        # Scoring and rule evidence use the whole window and are available when the alert opens.
        if (
            explanation is not None
            and alert.flag != "CHECK_ERROR"
            and as_of >= max(alert.window_end, alert.opened_at)
        ):
            hits = tuple(alert.velocity_rule_hits)
            with observe("tool.call", tool="reasons") as t:
                model_reasons = record(
                    "reasons",
                    {"explanation": explanation, "velocity_rule_hits": hits},
                    tools.reasons(explanation, velocity_rule_hits=hits),
                )
                t.note(rows=len(model_reasons))

        facts = InvestigationFacts(
            account_id=summary.source.account_id,
            sent_count=summary.sent,
            received_count=summary.received,
            counterparty_count=summary.counterparties,
            sent_totals=[
                InvestigationAmount(currency=currency, amount=stats.total)
                for currency, stats in totals.sent.items()
            ],
            received_totals=[
                InvestigationAmount(currency=currency, amount=stats.total)
                for currency, stats in totals.received.items()
            ],
            related_accounts=list(
                dict.fromkeys(item.account_id for item in related.relationships)
            ),
            related_total_paths=related.total_paths if related.truncated else None,
        )
        reasons = [
            InvestigationReason(
                reason_code=reason.reason_code,
                label=reason.label,
                value=reason.value,
                direction=reason.direction,
                description=reason.description,
                merged=reason.merged,
            )
            for reason in model_reasons
        ]
        with observe("investigator.wording") as o:
            wording, why = summarize(llm, facts, reasons, calls)
            o.note(outcome="llm" if wording else "fallback", reason=why)
        version = PROMPT_ID if wording is not None else None
        call_ids = [call.id for call in calls]
        note = InvestigationNote(
            note_id=evidence_id("note", call_ids, version, wording),
            alert_id=alert.alert_id,
            facts=facts,
            reasons=reasons,
            summary=wording,
            tool_call_ids=call_ids,
            prompt_version=version,
            provenance_checked=True,  # tool evidence and either a checked summary or no summary
        )
        return note, tuple(calls)
