"""Where the replay puts the alerts it opens: the `AlertSink` shape and an in-memory store.

`AlertSink` is the shape of `ekyc.service.monitoring.AlertStore` (this package may not import the service
layer, so the one method is written out here, and any `AlertStore` fits). `InMemoryAlertStore`
is the reference implementation of the rules `AlertStore` states: the CLI's default and the
store the contract tests (`tests/unit/test_alert_store_contract.py`) are written against. The
alert table's store is added there too, and the CLI takes it in `eval/replay_aml.py`.
"""

from datetime import datetime
from typing import Protocol

from ekyc.contracts.alert import Alert, AlertExplanation


class AlertSink(Protocol):
    def open(self, alert: Alert, explanation: AlertExplanation | None) -> bool: ...


class InMemoryAlertStore:
    """One alert per `(account_id, window_start)`. A scored alert is never replaced, and a
    CHECK_ERROR alert never replaces anything; a CHECK_ERROR alert with no case open
    (`case_id is None`) is replaced by the scored alert of a later replay of the same window.
    The replay derives `alert_id` from the account and the window, so the replacement keeps it."""

    def __init__(self) -> None:
        self.alerts: dict[tuple[str, datetime], Alert] = {}
        self.explanations: dict[str, AlertExplanation] = {}

    def open(self, alert: Alert, explanation: AlertExplanation | None) -> bool:
        key = (alert.account_id, alert.window_start)
        stored = self.alerts.get(key)
        if stored is not None and (
            stored.score is not None
            or stored.case_id is not None
            or alert.score is None
        ):
            return False
        self.alerts[key] = alert
        if explanation is not None and alert.explanation_ref is not None:
            self.explanations[alert.explanation_ref] = explanation
        return True
