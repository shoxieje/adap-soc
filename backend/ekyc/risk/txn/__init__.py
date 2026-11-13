"""Check #11: fraud / transaction anomaly (XGBoost + SHAP + velocity rules), offline (L1 only)."""

from ekyc.checks.base import StubCheck

TXN_ANOMALY = StubCheck(name="txn_anomaly", number=11)
