"""Unit tests for uncapped onboarding account opening, dynamic demo account picking, and AdminUser guard."""

import uuid
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime
from typing import Any

import pandas as pd
import pytest
from fastapi import HTTPException

from app.api.deps import get_current_admin
from app.bank import PROVISIONAL_PREFIX, open_account
from app.demo_bank import pick_demo_accounts
from app.models import BankAccount, Role, User


def _synthetic_frame() -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    # 15 Day-1 laundering senders (short histories)
    for i in range(15):
        rows.append(
            {
                "at": datetime(2022, 9, 7, 10, i % 60),
                "from_account": f"001/DIRTY{i:03d}",
                "to_account": f"002/RECV{i:03d}",
                "is_laundering": 1,
            }
        )
    # 25 clean accounts with >= 10 txns each (short histories <= 40)
    for i in range(25):
        acc = f"003/CLEAN{i:03d}"
        for j in range(10):
            rows.append(
                {
                    "at": datetime(2022, 9, 5, 9, j),
                    "from_account": acc,
                    "to_account": f"004/PEER{j:03d}",
                    "is_laundering": 0,
                }
            )
    return pd.DataFrame(rows)


def test_pick_demo_accounts_is_uncapped_and_respects_exclude() -> None:
    df = _synthetic_frame()
    assert pick_demo_accounts(df, 0) == []

    small = pick_demo_accounts(df, 3)
    assert len(small) == 3
    assert len(set(small)) == 3
    # Even indices prefer dirty Day-1 senders, odd indices prefer clean accounts
    assert small[0].startswith("001/DIRTY")
    assert small[1].startswith("003/CLEAN")
    assert small[2].startswith("001/DIRTY")

    large = pick_demo_accounts(df, 30, exclude={small[0], small[1]})
    assert len(large) == 30
    assert len(set(large)) == 30
    assert small[0] not in large
    assert small[1] not in large


class _FakeExecResult:
    def __init__(self, value: BankAccount | None) -> None:
        self._value = value

    def first(self) -> BankAccount | None:
        return self._value


class _FakeSession:
    def __init__(self, existing: list[BankAccount]) -> None:
        self.accounts = list(existing)
        self.flushed = False

    def exec(self, stmt: Any) -> _FakeExecResult:
        sql_text = str(stmt)
        params = stmt.compile().params
        if "hold_order IS NOT NULL" in sql_text:
            free = sorted(
                (
                    a
                    for a in self.accounts
                    if a.hold_order is not None and a.owner_id is None
                ),
                key=lambda a: a.hold_order or 0,
            )
            return _FakeExecResult(free[0] if free else None)
        owner_id = next(iter(params.values()))
        mine = next((a for a in self.accounts if a.owner_id == owner_id), None)
        return _FakeExecResult(mine)

    def add(self, obj: BankAccount) -> None:
        if obj not in self.accounts:
            self.accounts.append(obj)

    def begin_nested(self) -> AbstractContextManager[None]:
        return nullcontext()  # nothing here can refuse a claim

    def flush(self) -> None:
        self.flushed = True


def test_open_account_creates_provisional_account_when_no_held_slot_exists() -> None:
    owner_a = uuid.uuid4()
    owner_b = uuid.uuid4()
    session: Any = _FakeSession([BankAccount(account_id="888/HELD0001", hold_order=1)])

    first = open_account(session, owner_a)
    assert first.account_id == "888/HELD0001"
    assert first.owner_id == owner_a
    # An opened slot leaves the spare numbering, so a reload can number new spares from 1
    assert first.hold_order is None

    # Repeat call returns the same account
    assert open_account(session, owner_a) is first

    # Next approval when pool is empty creates an uncapped provisional account
    second = open_account(session, owner_b)
    assert second.account_id.startswith(PROVISIONAL_PREFIX)
    assert second.owner_id == owner_b
    assert second.opened_at is not None


def test_admin_guard_requires_reviewer_and_superuser() -> None:
    admin = User(
        email="admin@example.com",
        hashed_password="x",
        role=Role.reviewer,
        is_superuser=True,
    )
    assert get_current_admin(admin) is admin

    reviewer = User(
        email="rev@example.com",
        hashed_password="x",
        role=Role.reviewer,
        is_superuser=False,
    )
    with pytest.raises(HTTPException) as exc:
        get_current_admin(reviewer)
    assert exc.value.status_code == 403
