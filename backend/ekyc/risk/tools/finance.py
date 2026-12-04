"""Exact money arithmetic for the investigator: Decimal, per currency (data.md §5)."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from decimal import Context, Decimal, localcontext
from itertools import pairwise

from ekyc.contracts.finance import (
    AccountRelationship,
    AccountSummary,
    AmountStats,
    AmountTotals,
    FinanceSource,
    FinanceWindow,
    RelatedAccounts,
    TransferLeg,
    UsdEstimate,
)
from ekyc.contracts.transaction import TotalsByCurrency, Transaction

MAX_PATHS = (
    200  # a hub account can reach thousands of paths (D-041); the caller pages by limit
)


def _within(txn: Transaction, start: datetime, end: datetime) -> bool:
    if (txn.at.tzinfo is None) != (start.tzinfo is None):
        raise ValueError(
            f"transaction {txn.txn_id} and the window mix naive and timezone-aware times"
        )
    return start <= txn.at < end


def _account_rows(
    account_id: str, txns: Iterable[Transaction], start: datetime, end: datetime
) -> list[Transaction]:
    return [
        t
        for t in txns
        if (t.from_account == account_id or t.to_account == account_id)
        and _within(t, start, end)
    ]


def account_summary(
    account_id: str, txns: Iterable[Transaction], window: FinanceWindow
) -> AccountSummary:
    """Account activity in [start, min(end, as_of)), using the account's own currency legs."""
    start, end = window.bounds()
    rows = _account_rows(account_id, txns, start, end)
    sent = [t for t in rows if t.from_account == account_id]
    received = [t for t in rows if t.to_account == account_id]
    peers = {t.to_account for t in sent} | {t.from_account for t in received}
    currencies = {t.payment_currency for t in sent} | {
        t.receiving_currency for t in received
    }
    source = FinanceSource(account_id=account_id, start=start, end=end, rows=len(rows))
    return AccountSummary(
        source=source,
        sent=len(sent),
        received=len(received),
        counterparties=len(peers - {account_id}),
        currencies=sorted(currencies),
        payment_formats=sorted({t.payment_format for t in rows}),
        first_at=min((t.at for t in rows), default=None),
        last_at=max((t.at for t in rows), default=None),
    )


def _amounts(
    txns: Iterable[Transaction], *, receiving: bool = False
) -> dict[str, list[Decimal]]:
    grouped: defaultdict[str, list[Decimal]] = defaultdict(list)
    for txn in txns:
        if receiving:
            grouped[txn.receiving_currency].append(txn.amount_received)
        else:
            grouped[txn.payment_currency].append(txn.amount_paid)
    return dict(sorted(grouped.items()))


def _total(amounts: list[Decimal]) -> Decimal:
    # Reserve digits for the full span of the inputs and any carry from adding them.
    highest = max(amount.adjusted() for amount in amounts)
    lowest = min(int(amount.as_tuple().exponent) for amount in amounts)
    # Digits from the highest place to the lowest are `highest - lowest + 1`; the carry of a sum
    # of n amounts adds at most len(str(n)) more.
    with localcontext(Context(prec=highest - lowest + 1 + len(str(len(amounts))))):
        total = sum(amounts, Decimal(0))
        # The same value without the zeros a storage scale pads past the cents:
        # 16675.940000 -> 16675.94, 100.000000 -> 100.00, 0.01234500 -> 0.012345
        if int(total.as_tuple().exponent) < -2:
            total = max(total.normalize(), total.quantize(Decimal("0.01")), key=_places)
        return total


def _places(amount: Decimal) -> int:
    return -int(amount.as_tuple().exponent)


def _totals(grouped: dict[str, list[Decimal]]) -> dict[str, Decimal]:
    return {currency: _total(amounts) for currency, amounts in grouped.items()}


def _stats(amounts: list[Decimal]) -> AmountStats:
    total = _total(amounts)
    with localcontext(Context(prec=28)):
        return AmountStats(
            transactions=len(amounts),
            total=total,
            average=total / len(amounts),
            maximum=max(amounts),
        )


def _usd_estimate(
    sent: dict[str, list[Decimal]], received: dict[str, list[Decimal]]
) -> UsdEstimate:
    from ekyc.risk.aml.fx import fx_sha256, load_fx

    table = load_fx()
    currencies = sent.keys() | received.keys()
    missing = sorted(currencies - table.keys())
    if missing:
        raise ValueError(f"not in fx_v1: {', '.join(missing)}")
    rates = {currency: table[currency] for currency in sorted(currencies)}

    def convert(grouped: dict[str, list[Decimal]]) -> AmountStats | None:
        with localcontext(Context(prec=28)):
            usd = [
                amount / rates[currency]
                for currency, amounts in grouped.items()
                for amount in amounts
            ]
        return _stats(usd) if usd else None

    return UsdEstimate(
        sha256=fx_sha256(),
        units_per_usd=rates,
        sent=convert(sent),
        received=convert(received),
    )


def amount_totals(
    account_id: str,
    txns: Iterable[Transaction],
    window: FinanceWindow,
    *,
    usd_estimate: bool = False,
) -> AmountTotals:
    """Sent and received statistics by original currency, plus an fx_v1 USD estimate if asked."""
    start, end = window.bounds()
    rows = _account_rows(account_id, txns, start, end)
    sent = _amounts(t for t in rows if t.from_account == account_id)
    received = _amounts((t for t in rows if t.to_account == account_id), receiving=True)
    source = FinanceSource(account_id=account_id, start=start, end=end, rows=len(rows))
    return AmountTotals(
        source=source,
        sent={c: _stats(amounts) for c, amounts in sent.items()},
        received={c: _stats(amounts) for c, amounts in received.items()},
        usd_estimate=_usd_estimate(sent, received) if usd_estimate else None,
    )


def paid_by(account_id: str, txns: Iterable[Transaction]) -> TotalsByCurrency:
    """What the account sent, summed exactly per payment currency."""
    sent = _amounts(t for t in txns if t.from_account == account_id)
    count = sum(len(amounts) for amounts in sent.values())
    return TotalsByCurrency(
        account_id=account_id, transactions=count, totals=_totals(sent)
    )


def related_accounts(
    account_id: str,
    txns: Iterable[Transaction],
    window: FinanceWindow,
    *,
    hops: int = 2,
    limit: int = 20,
) -> RelatedAccounts:
    """Directed paths to or from the account, ranked by hop count then account IDs.

    Returns the first `limit` paths (at most MAX_PATHS) with the total count, so a cut list
    never reads as complete.
    """
    start, end = window.bounds()
    if hops not in (1, 2):
        raise ValueError("hops must be 1 or 2")
    if not 1 <= limit <= MAX_PATHS:
        raise ValueError(f"limit must be between 1 and {MAX_PATHS}")
    edges: defaultdict[tuple[str, str], list[Transaction]] = defaultdict(list)
    for txn in txns:
        if txn.from_account != txn.to_account and _within(txn, start, end):
            edges[txn.from_account, txn.to_account].append(txn)

    outgoing = {receiver for sender, receiver in edges if sender == account_id}
    incoming = {sender for sender, receiver in edges if receiver == account_id}
    paths: list[tuple[str, ...]] = [(account_id, other) for other in outgoing]
    paths.extend((other, account_id) for other in incoming)
    if hops == 2:
        for sender, receiver in edges:
            if sender in outgoing and receiver != account_id:
                paths.append((account_id, sender, receiver))
            if receiver in incoming and sender != account_id:
                paths.append((sender, receiver, account_id))

    selected = sorted(paths, key=lambda path: (len(path), path))[:limit]
    used_edges = {edge for path in selected for edge in pairwise(path)}
    transfers = {}
    for sender, receiver in used_edges:
        rows = edges[sender, receiver]
        transfers[sender, receiver] = TransferLeg(
            from_account=sender,
            to_account=receiver,
            transactions=len(rows),
            paid=_totals(_amounts(rows)),
            received=_totals(_amounts(rows, receiving=True)),
        )
    relationships: list[AccountRelationship] = []
    for path in selected:
        other = path[-1] if path[0] == account_id else path[0]
        legs = [transfers[edge] for edge in pairwise(path)]
        relationships.append(AccountRelationship(account_id=other, legs=legs))
    count = sum(leg.transactions for leg in transfers.values())
    source = FinanceSource(account_id=account_id, start=start, end=end, rows=count)
    return RelatedAccounts(
        source=source,
        relationships=relationships,
        total_paths=len(paths),
        truncated=len(paths) > len(selected),
    )
