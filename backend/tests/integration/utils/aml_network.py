"""One replay run's open alerts as the AML network reads them, for the route and the chatbot.

The current run has three linked alerts and eleven alerts paying one hub on 7 Sep, a decided
alert and an alert with no review case, both paying the same counterparty as the linked ones;
an earlier run has an open alert paying it too. `NW/A` has a holder.
"""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import delete, update
from sqlmodel import Session, col, select

from app.models import AlertRow, BankAccount, BusinessClock, ReviewCase
from ekyc.contracts.alert import (
    AlertExplanation,
    FeatureContribution,
    TransactionExplanation,
)
from tests.integration.utils.user import create_random_user

OLD, NOW = "nw-it-old", "nw-it-now"
D7 = date(2022, 9, 7)
OPENED = datetime.combine(D7, time()) + timedelta(days=1)
HOLDER = "Khách Mẫu A"  # synthetic
HUB_PAYERS = 11  # one more than `aml_network.HUB`


def pay(tid: str, src: str, dst: str, amount: str, currency: str = "US Dollar") -> Any:
    return {
        "id": tid,
        "from_account": src,
        "to_account": dst,
        "amount_paid": amount,
        "currency_paid": currency,
        "at": datetime.combine(D7, time(10)).isoformat(),
    }


def _explanation() -> dict[str, Any]:
    return AlertExplanation(
        model_version="aml-1/r02",
        items=[
            TransactionExplanation(
                transaction_id="1",
                score=0.9,
                contributions=[
                    FeatureContribution(feature="from_fan_out", value=12, shap=0.5)
                ],
            )
        ],
    ).model_dump(mode="json")


def _alert(
    run: str, alert_id: str, account: str, txns: list[Any], **kw: Any
) -> AlertRow:
    start = datetime.combine(D7, time())
    return AlertRow(
        run_id=run,
        alert_id=alert_id,
        account_id=account,
        counterparty_account_ids=[],
        window_start=start,
        window_end=start + timedelta(days=1),
        opened_at=OPENED,
        transaction_ids=[t["id"] for t in txns],
        transactions=txns,
        velocity_rule_hits=kw.pop("rules", []),
        error_reasons=[],
        model_version="aml-1/r02",
        threshold=0.05,
        **kw,
    )


def _case(run: str, alert_id: str, status: str = "open") -> ReviewCase:
    return ReviewCase(
        case_id=f"{run}-{alert_id}",
        kind="transaction_alert",
        status=status,
        opened_at=OPENED,
        run_id=run,
        alert_id=alert_id,
    )


@contextmanager
def seeded_network(db: Session) -> Generator[None]:
    """The rows above, removed afterwards; the run current before is current again."""
    was_current = db.exec(
        select(BusinessClock.run_id).where(col(BusinessClock.is_current))
    ).all()
    db.connection().execute(update(BusinessClock).values(is_current=False))
    db.add(BusinessClock(run_id=OLD, offset_days=0, last_day=D7, is_current=False))
    db.add(BusinessClock(run_id=NOW, offset_days=0, last_day=D7, is_current=True))
    owner = create_random_user(db)
    owner.full_name = HOLDER
    db.add(owner)
    db.add(BankAccount(account_id="NW/A", owner_id=owner.id))
    alerts = [
        _alert(
            NOW,
            "A1",
            "NW/A",
            [pay("1", "NW/A", "NW/X", "100"), pay("2", "NW/A", "NW/B", "50")],
            score=0.9,
            rules=["RAPID_FAN_OUT"],
            explanation=_explanation(),
            trace_id="nwtracea1",
        ),
        _alert(
            NOW,
            "A2",
            "NW/B",
            [pay("2", "NW/A", "NW/B", "50"), pay("3", "NW/B", "NW/Y", "10", "Euro")],
            score=0.4,
            rules=["BURST_OUT"],
        ),
        _alert(NOW, "A3", "NW/C", [pay("4", "NW/C", "NW/Z", "30")], score=0.7),
        *(
            _alert(
                NOW,
                f"H{i:02}",
                f"NW/H{i:02}",
                [pay(f"h{i}", f"NW/H{i:02}", "NW/HUB", "1")],
            )
            for i in range(HUB_PAYERS)
        ),
        _alert(NOW, "D1", "NW/D", [pay("5", "NW/D", "NW/X", "5")], score=0.99),
        _alert(NOW, "E1", "NW/E", [pay("6", "NW/E", "NW/X", "5")], score=0.98),
        _alert(OLD, "A1", "NW/O", [pay("7", "NW/O", "NW/X", "5")], score=0.97),
    ]
    db.add_all(alerts)
    db.flush()  # the alerts before the cases that point at them
    db.add_all(
        [
            _case(NOW, "A1", "in_review"),
            _case(NOW, "A2"),
            _case(NOW, "A3"),
            *(_case(NOW, f"H{i:02}") for i in range(HUB_PAYERS)),
            _case(NOW, "D1", "decided"),
            _case(OLD, "A1"),
        ]
    )
    db.commit()
    try:
        yield
    finally:
        db.rollback()
        conn = db.connection()
        conn.execute(delete(AlertRow).where(col(AlertRow.run_id).in_([OLD, NOW])))
        conn.execute(delete(BankAccount).where(col(BankAccount.account_id) == "NW/A"))
        conn.execute(
            delete(BusinessClock).where(col(BusinessClock.run_id).in_([OLD, NOW]))
        )
        if was_current:
            conn.execute(
                update(BusinessClock)
                .where(col(BusinessClock.run_id) == was_current[0])
                .values(is_current=True)
            )
        db.commit()
        db.expunge_all()
