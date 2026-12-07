"""Alert and InvestigationNote: the transaction leg.

An alert opens a HITL case. Nothing locks an account automatically (policy T1, D-008).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ekyc.contracts.transaction import AccountId, Currency, Money

SUMMARY_MAX_LENGTH = 300


class Alert(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    alert_id: str
    # One alert per sending account per scoring window. The scoring unit is the transaction
    # (the labels are per transaction); the false-alarm rate is counted over transactions.
    account_id: str
    # the receiving accounts of the flagged transactions: in a fan-in the suspect is the
    # receiving (mule) account, so it must be on the alert too
    counterparty_account_ids: list[str] = Field(default_factory=list)
    window_start: datetime
    window_end: datetime
    opened_at: datetime
    transaction_ids: list[str] = Field(min_length=1)  # the transactions T1 flagged
    # highest #12 AML score among them; None when #12 errored (T1 CHECK_ERROR). Amounts are
    # never stored here: they come from finance tools.
    score: float | None
    threshold: float | None
    velocity_rule_hits: list[str] = Field(
        default_factory=list
    )  # evidence, not a trigger
    # SHAP values / graph evidence, stored by reference
    explanation_ref: str | None = None
    case_id: str | None = None
    # T1's flag: CHECK_ERROR when #12 errored (no score), with #12's reasons (MODEL_MISSING,
    # MODEL_HASH_MISMATCH, ...) so the reviewer sees why; None and [] on a scored alert
    flag: Literal["CHECK_ERROR"] | None = None
    error_reasons: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _window_is_ordered(self) -> Alert:
        if self.window_end < self.window_start:
            raise ValueError("window_end is before window_start")
        return self


class FeatureContribution(BaseModel):
    """One TreeSHAP term of a #12 score (log-odds): what the investigator reads, never computes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    feature: str
    # The feature's value for the scored transaction; None for an amount in US Dollars
    # (`*_usd_equiv`): a model input only, never quoted as money (data.md §5). The `shap` stays.
    value: float | None
    shap: float  # its contribution to the score's margin, positive = towards laundering


class TransactionExplanation(BaseModel):
    """Why #12 scored one transaction as it did: its score and its largest TreeSHAP terms."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    transaction_id: str
    score: float
    contributions: list[FeatureContribution]


class AlertExplanation(BaseModel):
    """What an alert's `explanation_ref` points at: the highest-scoring flagged transactions
    (at most ten, highest first), with the model run that scored them. Read-only for the
    investigator; amounts never appear here."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    model_version: str  # e.g. "aml-1/r02"
    items: list[TransactionExplanation] = Field(max_length=10)


class InvestigationAmount(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    amount: Money
    currency: Currency


class InvestigationFacts(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    account_id: AccountId
    sent_count: int = Field(ge=0)
    received_count: int = Field(ge=0)
    counterparty_count: int = Field(ge=0)
    sent_totals: list[InvestigationAmount]
    received_totals: list[InvestigationAmount]
    related_accounts: list[AccountId]
    related_total_paths: int | None  # only present when the tool truncated its list


class InvestigationReason(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    reason_code: str
    label: str
    value: str | None
    direction: (
        Literal["increase", "decrease"] | None
    )  # None for a rule hit without SHAP
    description: str
    merged: int = Field(ge=1)


class InvestigationNote(BaseModel):
    """Tool evidence and an optional, non-binding AI summary for the reviewer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    note_id: str
    alert_id: str
    facts: InvestigationFacts
    reasons: list[InvestigationReason]
    summary: str | None = Field(max_length=SUMMARY_MAX_LENGTH)
    tool_call_ids: list[str]
    prompt_version: str | None  # the prompt for an accepted summary
    provenance_checked: bool
