"""Finance tools: exact money per currency, never added across currencies (data.md §5).

Every figure the investigator quotes comes from one of these calls, so the arithmetic is
`Decimal` end to end: a float amount is rejected at the contract, not rounded.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from ekyc.contracts.finance import FinanceWindow
from ekyc.contracts.transaction import Transaction
from ekyc.risk.tools.finance import (
    MAX_PATHS,
    account_summary,
    amount_totals,
    paid_by,
    related_accounts,
)

T0 = datetime(2022, 9, 1, 8, 0, tzinfo=UTC)
A, B, C, D = ("bank-1/" + name for name in ("acc-a", "acc-b", "acc-c", "acc-d"))
CUTOFF = T0 + timedelta(hours=1)
WINDOW = FinanceWindow(start=T0, end=T0 + timedelta(days=1), as_of=CUTOFF)


def _txn(
    txn_id: str,
    amount: str,
    currency: str,
    sender: str = "bank-1/acc-a",
    receiver: str = "bank-1/acc-b",
    *,
    at: datetime = T0,
) -> Transaction:
    return Transaction(
        txn_id=txn_id,
        at=at,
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


def test_summary_counts_each_side_and_cites_only_rows_in_the_window() -> None:
    last = T0 + timedelta(minutes=2)
    rows = [
        _txn("1", "1", "Euro", C, A, at=last),
        _txn("2", "1", "US Dollar"),
        _txn("3", "1", "US Dollar", A, A),
        _txn("4", "1", "Yen", A, D, at=CUTOFF),
        _txn("5", "1", "Yen", D, A, at=T0 - timedelta(seconds=1)),
    ]
    summary = account_summary(A, iter(rows), WINDOW)
    assert (summary.sent, summary.received, summary.counterparties) == (2, 2, 2)
    assert summary.currencies == ["Euro", "US Dollar"]
    assert summary.payment_formats == ["ACH"]
    assert (summary.first_at, summary.last_at) == (T0, last)
    assert (summary.source.account_id, summary.source.rows) == (A, 3)
    assert (summary.source.start, summary.source.end) == (T0, CUTOFF)


def test_amount_totals_use_each_accounts_own_amount_and_currency() -> None:
    cross_currency = _txn("4", "3.50", "Euro", C, A).model_copy(
        update={"receiving_currency": "US Dollar", "amount_received": Decimal("4.10")}
    )
    rows = [
        _txn("1", "0.10", "US Dollar"),
        _txn("2", "0.20", "US Dollar"),
        _txn("3", "8.10", "Euro"),
        cross_currency,
        _txn("5", "900", "US Dollar", D, A, at=CUTOFF + timedelta(seconds=1)),
    ]
    amounts = amount_totals(A, rows, WINDOW)
    usd = amounts.sent["US Dollar"]
    assert usd.transactions == 2
    assert usd.total == Decimal("0.30")
    assert usd.average == Decimal("0.15")
    assert usd.maximum == Decimal("0.20")
    assert amounts.sent["Euro"].total == Decimal("8.10")
    assert list(amounts.received) == ["US Dollar"]
    assert amounts.received["US Dollar"].total == Decimal("4.10")
    assert amounts.model_dump(mode="json")["sent"]["US Dollar"]["total"] == "0.30"
    assert amounts.usd_estimate is None
    assert amounts.source.rows == 4


def test_usd_estimate_cites_the_fixed_table_and_keeps_original_currencies() -> None:
    rows = [_txn("1", "0.8534", "Euro"), _txn("2", "2", "US Dollar")]
    amounts = amount_totals(A, rows, WINDOW, usd_estimate=True)
    assert amounts.sent["Euro"].total == Decimal("0.8534")
    fx = amounts.usd_estimate
    assert fx is not None and fx.sent is not None
    assert fx.basis == "estimate"
    assert fx.table == "fx_v1" and len(fx.sha256) == 64
    assert fx.units_per_usd["Euro"] == Decimal("0.8534")
    assert (fx.sent.total, fx.sent.average, fx.sent.maximum) == (
        Decimal("3"),
        Decimal("1.5"),
        Decimal("2"),
    )
    assert fx.received is None


def test_related_accounts_counts_shared_source_rows_once() -> None:
    rows = [
        _txn("1", "1.30", "Euro"),
        _txn("2", "2.10", "US Dollar"),
        _txn("3", "5", "Euro", C, A),
        _txn("4", "6", "US Dollar", B, D),
        _txn("5", "7", "Euro", D, C),
        _txn("6", "99", "Yen", B, C, at=CUTOFF),
        _txn("7", "99", "Yen", A, A),
    ]
    result = related_accounts(A, iter(rows), WINDOW)
    paths = [
        [(leg.from_account, leg.to_account) for leg in relation.legs]
        for relation in result.relationships
    ]
    assert paths == [[(A, B)], [(C, A)], [(A, B), (B, D)], [(D, C), (C, A)]]
    assert [relation.account_id for relation in result.relationships] == [B, C, D, D]
    first, second = result.relationships[2].legs
    assert first.transactions == 2
    assert first.paid == {"Euro": Decimal("1.30"), "US Dollar": Decimal("2.10")}
    assert second.transactions == 1
    assert second.received == {"US Dollar": Decimal("6")}
    assert (result.source.end, result.source.rows) == (CUTOFF, 5)
    assert len(related_accounts(A, rows, WINDOW, hops=1).relationships) == 2
    limited = related_accounts(A, reversed(rows), WINDOW, limit=3)
    assert limited.relationships == result.relationships[:3]
    assert limited.source.rows == 4
    assert (result.total_paths, result.truncated) == (4, False)
    assert (limited.total_paths, limited.truncated) == (4, True)


def test_a_hub_account_says_its_related_list_is_cut() -> None:
    rows = [_txn(str(i), "1", "Euro", A, f"bank-2/acc-{i:03d}") for i in range(300)]
    result = related_accounts(A, rows, WINDOW, hops=1)
    assert len(result.relationships) == 20
    assert (result.total_paths, result.truncated) == (300, True)


@pytest.mark.parametrize("limit", [0, MAX_PATHS + 1])
def test_a_limit_outside_the_cap_is_refused(limit: int) -> None:
    with pytest.raises(ValueError, match="limit"):
        related_accounts(A, [], WINDOW, limit=limit)


def test_three_hops_is_refused() -> None:
    with pytest.raises(ValueError, match="hops"):
        related_accounts(A, [], WINDOW, hops=3)


def test_a_window_that_ends_before_it_starts_is_refused() -> None:
    with pytest.raises(ValidationError, match="ends before it starts"):
        FinanceWindow(start=CUTOFF, end=T0, as_of=CUTOFF)


def test_a_window_mixing_naive_and_aware_times_is_refused() -> None:
    with pytest.raises(ValidationError, match="naive"):
        FinanceWindow(
            start=T0.replace(tzinfo=None), end=T0 + timedelta(days=1), as_of=CUTOFF
        )


def test_replay_naive_times_work_end_to_end() -> None:
    naive = FinanceWindow(
        start=T0.replace(tzinfo=None),
        end=(T0 + timedelta(days=1)).replace(tzinfo=None),
        as_of=CUTOFF.replace(tzinfo=None),
    )
    rows = [_txn("1", "1", "Euro", at=T0.replace(tzinfo=None))]
    assert account_summary(A, rows, naive).sent == 1


def test_naive_rows_in_an_aware_window_raise_a_clear_error() -> None:
    rows = [_txn("1", "1", "Euro", at=T0.replace(tzinfo=None))]
    with pytest.raises(ValueError, match="naive"):
        account_summary(A, rows, WINDOW)


def test_a_currency_missing_from_fx_v1_is_an_error() -> None:
    with pytest.raises(ValueError, match="not in fx_v1"):
        amount_totals(A, [_txn("1", "1", "Dogecoin")], WINDOW, usd_estimate=True)


def test_unknown_account_has_explicit_empty_results() -> None:
    rows = [_txn("1", "1", "Euro")]
    summary = account_summary(C, rows, WINDOW)
    amounts = amount_totals(C, rows, WINDOW)
    related = related_accounts(C, rows, WINDOW)
    assert summary.source == amounts.source == related.source
    assert (summary.source.account_id, summary.source.rows) == (C, 0)
    assert (summary.sent, summary.received, summary.counterparties) == (0, 0, 0)
    assert summary.first_at is summary.last_at is None
    assert summary.currencies == summary.payment_formats == []
    assert amounts.sent == amounts.received == {}
    assert related.relationships == []


@pytest.mark.parametrize(
    ("amounts", "expected"),
    [
        (["12.34", "90.00"], Decimal("102.34")),
        (["9", "9"], Decimal("18")),
        (["99.99", "0.01"], Decimal("100.00")),
        (["999999.99"] * 11, Decimal("10999999.89")),
    ],
)
def test_a_total_keeps_every_digit_when_the_sum_carries(
    amounts: list[str], expected: Decimal
) -> None:
    rows = [_txn(f"t{i}", a, "US Dollar") for i, a in enumerate(amounts)]
    total = paid_by(A, rows).totals["US Dollar"]
    assert total == expected
    assert str(total) == str(expected)


@pytest.mark.parametrize(
    ("amounts", "spelled"),
    [
        (["5505.180000"], "5505.18"),
        (["100.000000"], "100.00"),
        (["0.01234500"], "0.012345"),
        (["42.90", "10.10"], "53.00"),
    ],
)
def test_a_total_drops_the_zeros_a_storage_scale_pads_past_the_cents(
    amounts: list[str], spelled: str
) -> None:
    # The note quotes the total as the tool spells it (S-3): "5505.180000 Euro" reads as noise.
    rows = [_txn(f"t{i}", a, "Euro") for i, a in enumerate(amounts)]
    assert str(amount_totals(A, rows, WINDOW).sent["Euro"].total) == spelled
