"""The `alert` table as the replay's `AlertStore` (`ekyc.service.monitoring`).

One store per replay run (`run_id`). The rules are the ones `AlertStore` states and
`tests/unit/test_alert_store_contract.py` checks: one alert per account and window; a scored
alert is never replaced; a CHECK_ERROR alert replaces nothing; a CHECK_ERROR alert with no case
is replaced by the scored alert of the same window. One `INSERT ... ON CONFLICT DO UPDATE
... WHERE` keeps all four, so two writers cannot interleave between a read and a write.
`open` adds to the caller's session and does not commit: the day's tick commits its alerts
together (D-039).
"""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pandas as pd
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col

from app.models import AlertRow
from ekyc.contracts.alert import Alert, AlertExplanation

MAX_ALERT_TRANSACTIONS = 50


def build_transaction_lookup(
    day_df: pd.DataFrame,
) -> Callable[[list[str]], list[dict[str, Any]]]:
    """Index one replay day by `txn_id` so each opened alert stores up to 50 exact rows."""
    if day_df.empty:
        return lambda _ids: []
    by_id = day_df.drop_duplicates(subset=["txn_id"]).set_index("txn_id", drop=False)

    def lookup(transaction_ids: list[str]) -> list[dict[str, Any]]:
        wanted = [
            tid
            for tid in transaction_ids[:MAX_ALERT_TRANSACTIONS]
            if tid in by_id.index
        ]
        if not wanted:
            return []
        sub = by_id.loc[wanted]
        return [
            {
                "id": str(txn_id),
                "at": pd.Timestamp(at).isoformat(),
                "from_account": str(from_acc),
                "to_account": str(to_acc),
                "amount_paid": format(Decimal(str(amt_paid).strip()), "f"),
                "currency_paid": str(cur_paid).strip(),
                "amount_received": format(Decimal(str(amt_recv).strip()), "f"),
                "currency_received": str(cur_recv).strip(),
                "format": str(fmt).strip(),
            }
            for (
                txn_id,
                at,
                from_acc,
                to_acc,
                amt_paid,
                cur_paid,
                amt_recv,
                cur_recv,
                fmt,
            ) in zip(
                sub["txn_id"].tolist(),
                sub["at"].tolist(),
                sub["from_account"].tolist(),
                sub["to_account"].tolist(),
                sub["amount_paid"].tolist(),
                sub["payment_currency"].tolist(),
                sub["amount_received"].tolist(),
                sub["receiving_currency"].tolist(),
                sub["payment_format"].tolist(),
                strict=True,
            )
        ]

    return lookup


class SqlAlertStore:
    def __init__(
        self,
        session: Session,
        *,
        run_id: str,
        model_version: str | None = None,
        model_sha256: str | None = None,
        trace_id: str | None = None,
        transactions_for: Callable[[list[str]], list[dict[str, Any]]] | None = None,
    ) -> None:
        self.session = session
        self.run_id = run_id
        self.model_version = model_version
        self.model_sha256 = model_sha256
        self.trace_id = trace_id
        self.transactions_for = transactions_for

    def open(self, alert: Alert, explanation: AlertExplanation | None) -> bool:
        txns = (
            self.transactions_for(alert.transaction_ids)
            if self.transactions_for is not None
            else []
        )
        values: dict[str, Any] = {
            **alert.model_dump(mode="python"),
            "run_id": self.run_id,
            "explanation": explanation.model_dump(mode="json") if explanation else None,
            "transactions": txns,
            "model_version": self.model_version,
            "model_sha256": self.model_sha256,
            "trace_id": self.trace_id,
        }
        stmt = insert(AlertRow).values(**values)
        replaceable = (
            col(AlertRow.score).is_(None)
            & col(AlertRow.case_id).is_(None)
            & stmt.excluded.score.is_not(None)
        )
        upsert = stmt.on_conflict_do_update(
            index_elements=["run_id", "account_id", "window_start"],
            set_={k: stmt.excluded[k] for k in values if k != "run_id"},
            where=replaceable,
        ).returning(col(AlertRow.id))
        return self.session.exec(upsert).first() is not None
