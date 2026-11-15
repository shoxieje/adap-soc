"""Transaction: one transaction, normalised, and the per-currency totals the finance tools return.

The shape follows IBM AML HI-Small (data.md §3): a payment leg and a receiving leg, each with
its own currency, because a cross-currency row has two amounts. Money is `Decimal`, never
`float`; a float is rejected here, not rounded. The label (`is_laundering`) never rides on the
transaction: the model and the policy see only what the account did.

`txn_id` is the row's position in the frozen split (`ibmaml-hismall-split v1`), as a string;
the file has no id column. `Alert.transaction_ids`, replay and the finance tools all use it.

An account id is `<bank>/<account>`: the file names an account by its bank and its account
number together, so an account number alone could merge two banks' accounts.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints


def _no_float(value: object) -> object:
    if isinstance(value, float):
        raise ValueError("money is Decimal, never float (data.md §5)")
    return value


# Decimal from a Decimal, an int or a string; never from a float, never negative.
Money = Annotated[Decimal, BeforeValidator(_no_float), Field(ge=0)]
# "US Dollar " from a CSV is "US Dollar": one currency, one total.
Currency = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# "<bank>/<account>", e.g. "70/100428660": an account number is unique only within its bank.
AccountId = Annotated[str, StringConstraints(pattern=r"^[^/\s]+/[^/\s]+$")]


class Transaction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    txn_id: str
    at: datetime
    from_account: AccountId
    to_account: AccountId
    amount_paid: Money
    payment_currency: Currency
    amount_received: Money
    receiving_currency: Currency
    payment_format: str  # e.g. "ACH", "Cheque", "Credit Card", "Bitcoin"


class TotalsByCurrency(BaseModel):
    """Exact totals, one per currency. There is no grand total: currencies are never added."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    account_id: AccountId
    transactions: int = Field(ge=0)
    totals: dict[Currency, Money]
