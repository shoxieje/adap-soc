"""Integration tests on real Postgres for the demo bank: a customer's account and history, the
restriction an open alert puts on it, the staff list, and the account an approval opens."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlmodel import Session, col, select

from app import crud
from app.core.config import settings
from app.models import (
    BankAccount,
    BankTransaction,
    BusinessClock,
    OnboardingSession,
    User,
)
from app.stores.cases import SqlCaseStore
from tests.integration.api.routes.test_cases import API as CASES
from tests.integration.api.routes.test_cases import _play_a_day, _post
from tests.integration.api.routes.test_replay import synthetic  # noqa: F401
from tests.integration.utils.user import (
    authentication_token_from_email,
    create_random_user,
)
from tests.integration.utils.utils import random_email

API = settings.API_V1_STR


def _empty_bank(db: Session) -> None:
    db.execute(delete(BankTransaction))
    db.execute(delete(BankAccount))
    db.commit()


def _txn(
    txn_id: int,
    at: datetime,
    frm: str,
    to: str,
    *,
    amount_paid: Decimal = Decimal("12.50"),
    payment_currency: str = "US Dollar",
    amount_received: Decimal = Decimal("12.50"),
    receiving_currency: str = "US Dollar",
) -> BankTransaction:
    return BankTransaction(
        txn_id=txn_id,
        at=at,
        from_account=frm,
        to_account=to,
        amount_paid=amount_paid,
        payment_currency=payment_currency,
        amount_received=amount_received,
        receiving_currency=receiving_currency,
        payment_format="ACH",
    )


def _customer(client: TestClient, db: Session) -> tuple[User, dict[str, str]]:
    email = random_email()
    headers = authentication_token_from_email(client=client, email=email, db=db)
    user = crud.get_user_by_email(session=db, email=email)
    assert user is not None
    return user, headers


def _alerted_account(client: TestClient, h: dict[str, str]) -> tuple[str, str]:
    """Play a day; the first open alert's account and its case."""
    _play_a_day(client, h)
    item = client.get(CASES, headers=h, params={"status": "open"}).json()[0]
    return item["alert"]["account_id"], item["case"]["case_id"]


def test_an_open_alert_restricts_the_account_until_it_is_dismissed(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    _empty_bank(db)
    account_id, case_id = _alerted_account(client, h)
    user, me = _customer(client, db)
    db.add(BankAccount(account_id=account_id, owner_id=user.id))
    db.commit()

    acc = client.get(f"{API}/me/account", headers=me).json()
    assert acc["id"] == account_id and acc["status"] == "locked"

    locked = client.get(
        f"{API}/aml/accounts", headers=h, params={"status": "locked"}
    ).json()
    assert account_id in {a["id"] for a in locked["items"]}

    _post(client, f"/{case_id}/claim", h)
    decided = _post(
        client,
        f"/{case_id}/decision",
        h,
        json={"action": "approve", "reason_code": "EXPLAINED"},
    )
    assert decided.status_code == 200
    # the account's other alerts of the day, if any, decided the same way
    others = client.get(f"{API}/aml/accounts/{account_id}", headers=h).json()
    for other in others["alerts"]:
        if other != case_id:
            _post(client, f"/{other}/claim", h)
            _post(
                client,
                f"/{other}/decision",
                h,
                json={"action": "approve", "reason_code": "EXPLAINED"},
            )
    assert client.get(f"{API}/me/account", headers=me).json()["status"] == "active"


def test_a_locked_alert_keeps_the_restriction(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    _empty_bank(db)
    account_id, case_id = _alerted_account(client, h)
    user, me = _customer(client, db)
    db.add(BankAccount(account_id=account_id, owner_id=user.id))
    db.commit()
    _post(client, f"/{case_id}/claim", h)
    _post(
        client,
        f"/{case_id}/decision",
        h,
        json={"action": "reject", "reason_code": "STRUCTURING"},
    )
    assert client.get(f"{API}/me/account", headers=me).json()["status"] == "locked"


def test_a_customer_sees_only_what_has_happened_on_the_business_calendar(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    _empty_bank(db)
    _play_a_day(client, h)  # 7 Sep played, shown as 23 Dec 2026
    run = db.exec(select(BusinessClock).where(BusinessClock.is_current)).one()
    db.refresh(run)
    user, me = _customer(client, db)
    other_user = create_random_user(db)
    other_user.full_name = "Lê Thị Đối Tác"
    db.add(other_user)
    mine, theirs = "777/MINE0001", "777/THEIRS001"
    db.add(BankAccount(account_id=mine, owner_id=user.id))
    db.add(BankAccount(account_id=theirs, owner_id=other_user.id))
    base = 9_000_000
    db.add(
        _txn(
            base + 1,
            datetime(2022, 9, 6, 10, 0),
            theirs,
            mine,
            amount_paid=Decimal("85.34"),
            payment_currency="Euro",
            amount_received=Decimal("10540"),
            receiving_currency="Yen",
        )
    )  # before
    db.add(_txn(base + 2, datetime(2022, 9, 7, 23, 59), mine, theirs))  # played day
    db.add(_txn(base + 3, datetime(2022, 9, 7, 8, 0), mine, mine))  # to itself
    db.add(_txn(base + 4, datetime(2022, 9, 8, 0, 0), mine, theirs))  # not yet
    db.commit()

    rows = client.get(f"{API}/me/transactions", headers=me).json()
    assert [r["id"] for r in rows] == [str(base + 2), str(base + 3), str(base + 1)]
    shown = datetime.fromisoformat(rows[0]["at"])
    assert shown == datetime(2022, 9, 7, 23, 59, tzinfo=UTC) + timedelta(
        days=run.offset_days
    )
    assert Decimal(rows[0]["amount_usd"]) == Decimal("12.50")
    assert Decimal(rows[2]["amount_usd"]) == Decimal("100.00")
    assert [r["direction"] for r in rows] == ["out", "self", "in"]
    assert rows[0]["counterparty"] == "Lê Thị Đối Tác"
    assert rows[1]["counterparty"] == ""

    found = client.get(
        f"{API}/aml/accounts", headers=h, params={"q": user.email}
    ).json()
    assert [a["id"] for a in found["items"]] == [mine] and found["total"] == 1
    assert found["items"][0]["txn_count"] == 3


def test_an_approved_applicant_gets_the_next_kept_account_once(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    _empty_bank(db)
    db.add(BankAccount(account_id="888/KEPT0002", hold_order=2))
    db.add(BankAccount(account_id="888/KEPT0001", hold_order=1))
    user, me = _customer(client, db)
    assert client.get(f"{API}/me/account", headers=me).json() is None

    case_id = f"onb-{uuid.uuid4().hex[:8]}"
    db.add(OnboardingSession(case_id=case_id, owner_id=user.id, status="in_review"))
    db.flush()
    SqlCaseStore(db).open_for_applicant(
        case_id=case_id, applicant_id=str(user.id), opened_at=datetime.now(UTC)
    )
    db.commit()
    _post(client, f"/{case_id}/claim", h)
    decided = _post(
        client,
        f"/{case_id}/decision",
        h,
        json={"action": "approve", "reason_code": "DOCUMENTS_OK"},
    )
    assert decided.status_code == 200

    acc = client.get(f"{API}/me/account", headers=me).json()
    assert acc["id"] == "888/KEPT0001" and acc["status"] == "active"
    assert acc["opened_at"] is not None
    db.expire_all()
    free = db.exec(select(BankAccount).where(col(BankAccount.owner_id).is_(None))).all()
    assert [a.account_id for a in free] == ["888/KEPT0002"]


def test_a_rejected_applicant_gets_no_account(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    _empty_bank(db)
    db.add(BankAccount(account_id="888/KEPT0001", hold_order=1))
    user, me = _customer(client, db)
    case_id = f"onb-{uuid.uuid4().hex[:8]}"
    db.add(OnboardingSession(case_id=case_id, owner_id=user.id, status="in_review"))
    db.flush()
    SqlCaseStore(db).open_for_applicant(
        case_id=case_id, applicant_id=str(user.id), opened_at=datetime.now(UTC)
    )
    db.commit()
    _post(client, f"/{case_id}/claim", h)
    _post(
        client,
        f"/{case_id}/decision",
        h,
        json={"action": "reject", "reason_code": "FORGED"},
    )
    assert client.get(f"{API}/me/account", headers=me).json() is None


def test_staff_only(client: TestClient, db: Session) -> None:
    _, me = _customer(client, db)
    assert client.get(f"{API}/aml/accounts", headers=me).status_code == 403
