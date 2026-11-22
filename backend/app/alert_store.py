"""The `alert` table as the replay's `AlertStore` (`ekyc.service.monitoring`).

One store per replay run (`run_id`). The rules are the ones `AlertStore` states and
`tests/unit/test_alert_store_contract.py` checks: one alert per account and window; a scored
alert is never replaced; a CHECK_ERROR alert replaces nothing; a CHECK_ERROR alert with no case
is replaced by the scored alert of the same window. One `INSERT ... ON CONFLICT DO UPDATE
... WHERE` keeps all four, so two writers cannot interleave between a read and a write.
`open` adds to the caller's session and does not commit: the day's tick commits its alerts
together (D-039).
"""

from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col

from app.models import AlertRow
from ekyc.contracts.alert import Alert, AlertExplanation


class SqlAlertStore:
    def __init__(
        self,
        session: Session,
        *,
        run_id: str,
        model_version: str | None = None,
        model_sha256: str | None = None,
        trace_id: str | None = None,
    ) -> None:
        self.session = session
        self.run_id = run_id
        self.model_version = model_version
        self.model_sha256 = model_sha256
        self.trace_id = trace_id

    def open(self, alert: Alert, explanation: AlertExplanation | None) -> bool:
        values: dict[str, Any] = {
            **alert.model_dump(mode="python"),
            "run_id": self.run_id,
            "explanation": explanation.model_dump(mode="json") if explanation else None,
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
