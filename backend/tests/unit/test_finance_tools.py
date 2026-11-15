"""Finance tools: exact money per currency, never added across currencies (data.md §5).

Every figure the investigator quotes comes from one of these calls, so the arithmetic is
`Decimal` end to end: a float amount is rejected at the contract, not rounded.
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from ekyc.contracts.transaction import Transaction
from ekyc.risk.tools.finance import paid_by

T0 = datetime(2022, 9, 1, 8, 0, tzinfo=UTC)


def _txn(
    txn_id: str,
    amount: str,
    currency: str,
    sender: str = "bank-1/acc-a",
    receiver: str = "bank-1/acc-b",
) -> Transaction:
    return Transaction(
        txn_id=txn_id,
        at=T0,
        from_account=sender,
        to_account=receiver,
        amount_paid=Decimal(amount),
        payment_currency=currency,
        amount_received=Decimal(amount),
        receiving_currency=currency,
        payment_format="ACH",
    )


def test_totals_are_exact_decimals_per_currency() -> None:
    # 0.10 + 0.20 is 0.30 in Decimal; in binary float it is 0.30000000000000004
    txns = [
        _txn("t1", "0.10", "US Dollar"),
        _txn("t2", "0.20", "US Dollar"),
        _txn("t3", "5", "Euro"),
    ]
    totals = paid_by("bank-1/acc-a", txns)
    assert totals.account_id == "bank-1/acc-a"
    assert totals.transactions == 3
    assert totals.totals == {"US Dollar": Decimal("0.30"), "Euro": Decimal("5")}


def test_totals_never_add_across_currencies() -> None:
    totals = paid_by(
        "bank-1/acc-a", [_txn("t1", "1", "US Dollar"), _txn("t2", "1", "Euro")]
    )
    assert set(totals.totals) == {"US Dollar", "Euro"}
    assert not hasattr(totals, "total")  # there is no grand total to quote


def test_paid_by_counts_only_what_the_account_sent() -> None:
    txns = [
        _txn("t1", "3", "US Dollar", sender="bank-1/acc-a"),
        _txn("t2", "4", "US Dollar", sender="bank-1/acc-c", receiver="bank-1/acc-a"),
    ]
    assert paid_by("bank-1/acc-a", txns).totals == {"US Dollar": Decimal("3")}


@pytest.mark.parametrize("field", ["amount_paid", "amount_received"])
def test_a_float_amount_is_rejected(field: str) -> None:
    data = _txn("t1", "1", "US Dollar").model_dump()
    data[field] = 0.1
    with pytest.raises(ValidationError):
        Transaction.model_validate(data)


def test_a_transaction_rejects_unknown_fields() -> None:
    data = _txn("t1", "1", "US Dollar").model_dump()
    data["is_laundering"] = 1  # the label never rides on the transaction
    with pytest.raises(ValidationError):
        Transaction.model_validate(data)


@pytest.mark.parametrize("field", ["amount_paid", "amount_received"])
def test_a_negative_amount_is_rejected(field: str) -> None:
    data = _txn("t1", "1", "US Dollar").model_dump()
    data[field] = Decimal("-500")
    with pytest.raises(ValidationError):
        Transaction.model_validate(data)


def test_currency_whitespace_does_not_split_a_total() -> None:
    txns = [_txn("t1", "1", "US Dollar"), _txn("t2", "2", "US Dollar ")]
    assert paid_by("bank-1/acc-a", txns).totals == {"US Dollar": Decimal("3")}


def test_the_same_account_number_at_two_banks_is_two_accounts() -> None:
    txns = [
        _txn("t1", "3", "US Dollar", sender="bank-1/acc-a"),
        _txn("t2", "4", "US Dollar", sender="bank-2/acc-a"),
    ]
    assert paid_by("bank-1/acc-a", txns).totals == {"US Dollar": Decimal("3")}


@pytest.mark.parametrize("account", ["acc-a", "/acc-a", "bank-1/", "bank 1/acc-a"])
def test_an_account_id_without_its_bank_is_rejected(account: str) -> None:
    data = _txn("t1", "1", "US Dollar").model_dump()
    data["from_account"] = account
    with pytest.raises(ValidationError):
        Transaction.model_validate(data)
