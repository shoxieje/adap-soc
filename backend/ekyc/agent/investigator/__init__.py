"""Investigator agent: explains alerts with registered read-only tools."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Protocol
from uuid import uuid4

from ekyc.agent.guardrails.numbers import numbers_come_from_tools
from ekyc.agent.investigator.wording import PROMPT_ID, reword
from ekyc.agent.llm import DisabledLLM, LLMClient
from ekyc.contracts.alert import Alert, AlertExplanation, InvestigationNote
from ekyc.contracts.transaction import Transaction
from ekyc.observe import observe

if TYPE_CHECKING:
    from ekyc.contracts.finance import (
        AccountSummary,
        AmountTotals,
        FinanceWindow,
        RelatedAccounts,
    )
    from ekyc.risk.aml.reasons import Reason

TEMPLATE_NOTE_VERSION = "template-vi-v1"  # the fixed template, without LLM wording


class ReasonsTool(Protocol):
    def __call__(
        self, explanation: AlertExplanation, /, *, velocity_rule_hits: Sequence[str]
    ) -> list[Reason]: ...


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
) -> tuple[InvestigationNote, tuple[ToolCall, ...]]:
    """Render a Vietnamese note and return the tool calls that supplied its evidence.

    The template note is the evidence. `llm` may reword it; its wording is kept only if it passes
    the checks in `wording` (the evidence's numbers, currencies and reasons, no verdict or cause), else the
    template stands. With `DisabledLLM` the note is the template.
    """
    calls: list[ToolCall] = []

    def record[T](name: str, arguments: dict[str, object], result: T) -> T:
        calls.append(ToolCall(uuid4().hex, name, arguments, result))
        return result

    def finance_arguments() -> dict[str, object]:
        # the rows are the service's input, not the call's: keep their count, not the day's data
        return {"account_id": account, "window": window, "txn_count": len(rows)}

    with observe("investigator.run", alert_id=alert.alert_id):
        with observe("tool.call", tool="window"):
            window = tools.window(
                start=alert.window_start, end=alert.window_end, as_of=as_of
            )
        rows = tuple(transactions)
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

        model_reasons: list[Reason] = []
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

        sent = ", ".join(
            f"{stats.total} {currency}" for currency, stats in totals.sent.items()
        )
        received = ", ".join(
            f"{stats.total} {currency}" for currency, stats in totals.received.items()
        )
        peers = ", ".join(
            dict.fromkeys(item.account_id for item in related.relationships)
        )
        if related.truncated:
            peers += f" (danh sách bị cắt, tổng {related.total_paths} đường liên quan)"
        lines = [
            f"Tóm tắt tài khoản {summary.source.account_id}",
            f"Đã gửi {summary.sent} giao dịch, đã nhận {summary.received} giao dịch, "
            f"có {summary.counterparties} tài khoản đối tác trực tiếp.",
            f"Tổng tiền đã gửi — {sent or 'Không có giao dịch'}.",
            f"Tổng tiền đã nhận — {received or 'Không có giao dịch'}.",
            f"Tài khoản liên quan — {peers or 'Không có dữ liệu'}.",
            "Lý do từ mô hình",
        ]
        lines.extend(
            f"- {reason.label}"
            + (f" ({reason.value})" if reason.value is not None else "")
            + f". {reason.text}"
            for reason in model_reasons
        )
        if not model_reasons:
            lines.append("Không có lý do từ mô hình tại mốc xem xét.")

        text = "\n".join(lines)
        version = TEMPLATE_NOTE_VERSION
        with observe("investigator.wording") as o:
            reworded, why = reword(llm, text, calls)
            o.note(outcome="llm" if reworded else "fallback", reason=why)
        if reworded:
            text, version = reworded, PROMPT_ID
        note = InvestigationNote(
            note_id=uuid4().hex,
            alert_id=alert.alert_id,
            text=text,
            tool_call_ids=[call.id for call in calls],
            prompt_version=version,
            provenance_checked=numbers_come_from_tools(text, calls),
        )
        return note, tuple(calls)
