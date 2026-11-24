"""The finance tools' input window and results (data.md §5, D-049).

Every result cites its evidence: the queried account, the effective window and the number of
transaction rows behind it. Amounts are exact `Decimal` per original currency. A US Dollar
figure exists only as `UsdEstimate`: converted at `fx_v1`, labelled an estimate, with the rates
used and the table hash, and always next to the per-currency figures, never instead of them.
"""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ekyc.contracts.transaction import AccountId, Currency


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FinanceWindow(_Frozen):
    """`[start, min(end, as_of))`. All three are naive (replay's data-day time, D-040) or all aware."""

    start: datetime
    end: datetime
    as_of: datetime

    @model_validator(mode="after")
    def _one_kind_of_time(self) -> Self:
        if len({t.tzinfo is None for t in (self.start, self.end, self.as_of)}) > 1:
            raise ValueError(
                "start, end and as_of must be all naive or all timezone-aware"
            )
        if min(self.end, self.as_of) < self.start:
            raise ValueError("the effective window ends before it starts")
        return self

    def bounds(self) -> tuple[datetime, datetime]:
        return self.start, min(self.end, self.as_of)


class FinanceSource(_Frozen):
    account_id: AccountId
    start: datetime
    end: datetime
    rows: int = Field(ge=0)


class AccountSummary(_Frozen):
    source: FinanceSource
    sent: int = Field(ge=0)
    received: int = Field(ge=0)
    counterparties: int = Field(ge=0)
    currencies: list[Currency]
    payment_formats: list[str]
    first_at: datetime | None
    last_at: datetime | None


class AmountStats(_Frozen):
    transactions: int = Field(ge=1)
    total: Decimal
    average: Decimal
    maximum: Decimal


class UsdEstimate(_Frozen):
    """US Dollar figures at fixed `fx_v1` rates: an estimate to compare sizes, not an amount paid."""

    basis: Literal["estimate"] = "estimate"
    table: Literal["fx_v1"] = "fx_v1"
    sha256: str
    units_per_usd: dict[Currency, Decimal]
    sent: AmountStats | None
    received: AmountStats | None


class AmountTotals(_Frozen):
    source: FinanceSource
    sent: dict[Currency, AmountStats]
    received: dict[Currency, AmountStats]
    usd_estimate: UsdEstimate | None


class TransferLeg(_Frozen):
    from_account: AccountId
    to_account: AccountId
    transactions: int = Field(ge=1)
    paid: dict[Currency, Decimal]
    received: dict[Currency, Decimal]


class AccountRelationship(_Frozen):
    account_id: AccountId
    legs: list[TransferLeg]


class RelatedAccounts(_Frozen):
    """The first `limit` paths. `truncated` says more exist; `total_paths` says how many."""

    source: FinanceSource
    relationships: list[AccountRelationship]
    total_paths: int = Field(ge=0)
    truncated: bool
