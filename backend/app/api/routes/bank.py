"""The demo bank on screen: a customer's own account and transactions (`/me`), and every
account for staff (`/aml/accounts`). The rules (what has happened, the dates, restricted)
are in `app.bank`; this module only reads.
"""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlmodel import Session, col, select

from app.api.deps import CurrentUser, ReviewerUser, SessionDep
from app.api.routes.traces import MAX_SEARCH_LENGTH, escape_like
from app.bank import (
    ALERT_STATE_SQL,
    Seen,
    StandardTransaction,
    alert_states,
    count_transactions,
    seen,
    standardize_transaction,
    transactions_of,
)
from app.models import BankAccount, User

router = APIRouter(tags=["bank"])

AccountStatus = Literal["active", "locked"]
Direction = Literal["in", "out", "self"]
MY_TRANSACTIONS = 200
ACCOUNT_TRANSACTIONS = 200


class MyAccount(BaseModel):
    id: str
    holder: str
    status: AccountStatus
    opened_at: datetime | None


class MyTransaction(StandardTransaction):
    # "self": the account paid itself (IBM books a currency change or a reinvestment so)
    direction: Direction
    counterparty: str  # the other side's holder, or its account id; empty for "self"


class AccountSummary(BaseModel):
    id: str
    holder: str
    email: str | None
    status: AccountStatus
    opened_at: datetime | None
    max_score: float | None
    open_alerts: int
    txn_count: int


class AccountsPage(BaseModel):
    items: list[AccountSummary]
    total: int


class AccountDetail(BaseModel):
    account: AccountSummary
    transactions: list[StandardTransaction]
    alerts: list[str]  # case ids, newest first
    holders: dict[str, str]  # account id -> holder, for every account on the page


def _out(row: Any, s: Seen, *, inbound: bool = False) -> StandardTransaction:
    return standardize_transaction(
        txn_id=str(row.txn_id),
        at=row.at,
        from_account=row.from_account,
        to_account=row.to_account,
        amount=row.amount_received if inbound else row.amount_paid,
        currency=row.receiving_currency if inbound else row.payment_currency,
        payment_format=row.payment_format,
        s=s,
    )


def _holders(session: Session, account_ids: set[str]) -> dict[str, str]:
    if not account_ids:
        return {}
    rows = session.exec(
        select(BankAccount.account_id, User.full_name)
        .join(User, col(User.id) == col(BankAccount.owner_id))
        .where(col(BankAccount.account_id).in_(account_ids))
    ).all()
    return {a: name for a, name in rows if name}


# ------------------------------------------------------------------ the customer


@router.get("/me/account", response_model=MyAccount | None)
def read_my_account(session: SessionDep, user: CurrentUser) -> Any:
    """The caller's account, or null while they have none (not approved yet)."""
    acc = session.exec(
        select(BankAccount).where(BankAccount.owner_id == user.id)
    ).first()
    if acc is None:
        return None
    s = seen(session)
    state = alert_states(session, s.run_id, [acc.account_id]).get(acc.account_id)
    return MyAccount(
        id=acc.account_id,
        holder=user.full_name or user.email,
        status="locked" if state is not None and state.locked else "active",
        opened_at=acc.opened_at,
    )


@router.get("/me/transactions", response_model=list[MyTransaction])
def read_my_transactions(session: SessionDep, user: CurrentUser) -> Any:
    """The caller's newest transactions, up to what the bank has seen; empty without an
    account."""
    acc = session.exec(
        select(BankAccount).where(BankAccount.owner_id == user.id)
    ).first()
    if acc is None:
        return []
    s = seen(session)
    rows = transactions_of(session, acc.account_id, s.until, MY_TRANSACTIONS)
    others = {
        r.to_account if r.from_account == acc.account_id else r.from_account
        for r in rows
    }
    names = _holders(session, others)
    out = []
    direction: Direction
    for r in rows:
        if r.from_account == r.to_account:
            direction, other = "self", ""
        elif r.to_account == acc.account_id:
            direction, other = "in", r.from_account
        else:
            direction, other = "out", r.to_account
        out.append(
            MyTransaction(
                **_out(r, s, inbound=(direction == "in")).model_dump(),
                direction=direction,
                counterparty=names.get(other, other),
            )
        )
    return out


# ------------------------------------------------------------------ staff

_SORT = {
    "max_score": "s.max_score DESC NULLS LAST, b.account_id",
    "holder": "u.full_name {dir} NULLS LAST, b.account_id",
    "opened_at": "b.opened_at {dir} NULLS LAST, b.account_id",
}
_STATUS = {
    "all": "",
    "alert": "AND s.open_alerts > 0",
    "locked": "AND s.locked",
    "active": "AND NOT coalesce(s.locked, false)",
}


def build_account_search_filter(q: str) -> tuple[str, str | None]:
    """Build an escaped ILIKE filter clause and bound pattern for account search."""
    needle = q.strip()
    if not needle:
        return "", None
    clause = (
        " AND ("
        "u.full_name ILIKE :q ESCAPE '\\' OR "
        "u.email ILIKE :q ESCAPE '\\' OR "
        "b.account_id ILIKE :q ESCAPE '\\'"
        ")"
    )
    return clause, f"%{escape_like(needle)}%"


@router.get("/aml/accounts", response_model=AccountsPage)
def read_accounts(
    session: SessionDep,
    _: ReviewerUser,
    q: str = Query("", max_length=MAX_SEARCH_LENGTH),
    status: Literal["all", "alert", "locked", "active"] = "all",
    sort: str = "max_score",
    dir: Literal["asc", "desc"] = "desc",
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> Any:
    """Every account, one page at a time. `q` finds a holder, an email or an account id;
    sorting is by the highest alert score unless `holder` or `opened_at` is asked."""
    s = seen(session)
    order = _SORT.get(sort, _SORT["max_score"]).format(dir=dir.upper())
    if sort == "max_score" and dir == "asc":
        order = "s.max_score ASC NULLS LAST, b.account_id"
    params: dict[str, Any] = {"run": s.run_id or "", "offset": offset, "limit": limit}
    where = _STATUS[status]
    search_clause, search_param = build_account_search_filter(q)
    if search_param is not None:
        where += search_clause
        params["q"] = search_param
    cte = f"WITH s AS ({ALERT_STATE_SQL.format(only='')})"
    joins = f"""
        FROM bank_account b
        LEFT JOIN "user" u ON u.id = b.owner_id
        LEFT JOIN s ON s.account_id = b.account_id
        WHERE b.owner_id IS NOT NULL {where}"""
    conn = session.connection()
    total = conn.execute(text(f"{cte} SELECT count(*) {joins}"), params).scalar_one()
    rows = list(
        conn.execute(
            text(
                f"""{cte}
                SELECT b.account_id, b.opened_at, u.full_name, u.email,
                       s.max_score, coalesce(s.open_alerts, 0) AS open_alerts,
                       coalesce(s.locked, false) AS locked
                {joins}
                ORDER BY {order} OFFSET :offset LIMIT :limit"""
            ),
            params,
        )
    )
    counts = count_transactions(session, [r.account_id for r in rows], s.until)
    return AccountsPage(
        items=[
            AccountSummary(
                id=r.account_id,
                holder=r.full_name or r.account_id,
                email=r.email,
                status="locked" if r.locked else "active",
                opened_at=r.opened_at,
                max_score=r.max_score,
                open_alerts=int(r.open_alerts),
                txn_count=counts.get(r.account_id, 0),
            )
            for r in rows
        ],
        total=int(total),
    )


@router.get("/aml/accounts/{account_id:path}", response_model=AccountDetail)
def read_account(account_id: str, session: SessionDep, _: ReviewerUser) -> Any:
    """One account: its newest transactions up to what the bank has seen, its alert cases,
    and the holders of every account on the page."""
    acc = session.get(BankAccount, account_id)
    if acc is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "ACCOUNT_NOT_FOUND", "account_id": account_id},
        )
    s = seen(session)
    owner = session.get(User, acc.owner_id) if acc.owner_id else None
    state = alert_states(session, s.run_id, [account_id]).get(account_id)
    rows = transactions_of(session, account_id, s.until, ACCOUNT_TRANSACTIONS)
    holders = _holders(
        session,
        {account_id} | {r.from_account for r in rows} | {r.to_account for r in rows},
    )
    return AccountDetail(
        account=AccountSummary(
            id=account_id,
            holder=holders.get(account_id, account_id),
            email=owner.email if owner else None,
            status="locked" if state is not None and state.locked else "active",
            opened_at=acc.opened_at,
            max_score=state.max_score if state else None,
            open_alerts=state.open_alerts if state else 0,
            txn_count=count_transactions(session, [account_id], s.until).get(
                account_id, 0
            ),
        ),
        transactions=[_out(r, s) for r in rows],
        alerts=state.case_ids if state else [],
        holders=holders,
    )
