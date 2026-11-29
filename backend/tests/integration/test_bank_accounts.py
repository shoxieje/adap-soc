"""Opening an account when several workers (and reviewers) approve at once."""

import threading
import time

from sqlmodel import Session, select

from app.bank import open_account
from app.core.db import engine
from app.models import BankAccount
from tests.integration.utils.user import create_random_user


def test_two_approvals_of_one_owner_at_once_open_one_account(db: Session) -> None:
    owner = create_random_user(db).id
    barrier = threading.Barrier(2, timeout=10.0)
    opened: list[str] = []
    errors: list[BaseException] = []

    def approve() -> None:
        try:
            with Session(engine) as s:
                barrier.wait()
                account = open_account(s, owner)
                time.sleep(0.3)  # the other approval reaches open_account meanwhile
                s.commit()
                opened.append(account.account_id)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=approve) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20.0)
    try:
        assert not any(t.is_alive() for t in threads)
        assert not errors, errors
        assert len(opened) == 2 and len(set(opened)) == 1
    finally:
        with Session(engine) as s:
            for acc in s.exec(
                select(BankAccount).where(BankAccount.owner_id == owner)
            ).all():
                s.delete(acc)
            s.commit()
