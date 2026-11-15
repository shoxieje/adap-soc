"""Exact money arithmetic for the investigator: Decimal, per currency (data.md §5)."""

from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal

from ekyc.contracts.transaction import TotalsByCurrency, Transaction


def paid_by(account_id: str, txns: Iterable[Transaction]) -> TotalsByCurrency:
    """What the account sent, summed exactly per payment currency."""
    totals: defaultdict[str, Decimal] = defaultdict(Decimal)
    count = 0
    for txn in txns:
        if txn.from_account != account_id:
            continue
        totals[txn.payment_currency] += txn.amount_paid
        count += 1
    return TotalsByCurrency(
        account_id=account_id, transactions=count, totals=dict(totals)
    )
