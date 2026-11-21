"""#12 scorer: the trained XGBoost and its TreeSHAP, loaded only if it is the pinned file.

A model is a run directory `data/weights/aml-1/<run>/` holding `model.json` (XGBoost's JSON,
which loads without running code, D-038). `AmlModel.load(run_dir, sha256)` reads it only when
the file's SHA-256 is the pinned one; a missing, unreadable or different file raises
`ModelUnavailable`, which becomes a `CheckResult` with status `error`, never a pass.

Inputs are `MODEL_INPUTS`: the `window_features` columns and the `velocity_rules` columns,
all computed by the code training used. Contributions are XGBoost's own TreeSHAP
(`pred_contribs`), in log-odds: the terms plus the bias add up to the model's margin.
"""

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pandas as pd
import xgboost as xgb

from ekyc.contracts.alert import FeatureContribution
from ekyc.contracts.check import CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.risk.aml.features import FEATURES, window_features
from ekyc.risk.aml.fx import usd_amounts
from ekyc.risk.aml.rules import RULES, velocity_rules

MODEL_INPUTS: tuple[str, ...] = (*FEATURES, *RULES)
MODEL_FILE = "model.json"
MONEY_SUFFIX = "_usd_equiv"  # an amount through fx_v1: its value never leaves the model
DIGITS = 6  # contributions are rounded to this many decimals, so the text never wobbles


class ModelUnavailable(Exception):
    """The pinned model cannot be used. `code` is the reason code of the error result."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code

    def to_result(self, cfg: CheckThreshold) -> CheckResult:
        return CheckResult(
            check="aml",
            score=None,
            direction=cfg.direction,
            threshold=cfg.threshold,
            grey_zone=cfg.grey_zone,
            status="error",
            reasons=[self.code],
            evidence={},
            model_version="unavailable",
            latency_ms=0,
        )


def inputs(part: pd.DataFrame, fx: dict[str, Decimal]) -> pd.DataFrame:
    """The `MODEL_INPUTS` of each transaction of `part` (whole windows), in `part`'s order:
    the one place the features are built, for training and for replay."""
    usd = usd_amounts(part, fx)
    both = pd.concat([window_features(part, usd), velocity_rules(part, usd)], axis=1)
    return both[list(MODEL_INPUTS)]


def save(booster: xgb.Booster, run_dir: Path) -> str:
    """Write `model.json` into a new run directory; returns the file's SHA-256."""
    data = bytes(booster.save_raw("json"))
    run_dir.mkdir(parents=True, exist_ok=False)  # a run is never overwritten
    (run_dir / MODEL_FILE).write_bytes(data)
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class AmlModel:
    booster: xgb.Booster
    model_version: str  # "<model id>/<run>", e.g. "aml-1/r01"

    @classmethod
    def load(cls, run_dir: Path, sha256: str) -> AmlModel:
        path = run_dir / MODEL_FILE
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            raise ModelUnavailable("MODEL_MISSING") from None
        except OSError:
            raise ModelUnavailable("MODEL_UNREADABLE") from None
        if hashlib.sha256(data).hexdigest() != sha256:
            raise ModelUnavailable("MODEL_HASH_MISMATCH")
        booster = xgb.Booster()
        try:
            booster.load_model(bytearray(data))
        except xgb.core.XGBoostError:
            raise ModelUnavailable("MODEL_UNREADABLE") from None
        if booster.feature_names != list(MODEL_INPUTS):
            raise ModelUnavailable("MODEL_UNREADABLE")
        return cls(booster, f"{run_dir.parent.name}/{run_dir.name}")

    def _matrix(self, x: pd.DataFrame) -> xgb.DMatrix:
        missing = [c for c in MODEL_INPUTS if c not in x.columns]
        if missing:
            raise ValueError(f"missing inputs: {', '.join(missing)}")
        values = x[list(MODEL_INPUTS)].to_numpy("float32")
        if np.isnan(values).any():
            raise ValueError("NaN in the inputs: a feature is never missing")
        return xgb.DMatrix(values, feature_names=list(MODEL_INPUTS))

    def score(self, x: pd.DataFrame) -> npt.NDArray[np.float64]:
        """The probability of laundering, one per row, in `x`'s order."""
        return np.asarray(self.booster.predict(self._matrix(x)), dtype="float64")

    def contributions(self, x: pd.DataFrame) -> npt.NDArray[np.float64]:
        """TreeSHAP in log-odds: one column per `MODEL_INPUTS` then the bias."""
        return np.asarray(
            self.booster.predict(self._matrix(x), pred_contribs=True), dtype="float64"
        )

    def top_contributions(
        self, x: pd.DataFrame, k: int = 5
    ) -> list[list[FeatureContribution]]:
        """For each row the `k` largest terms by size; equal sizes keep `MODEL_INPUTS` order."""
        shap = self.contributions(x)[:, :-1]
        top: list[list[int]] = np.argsort(-np.abs(shap), axis=1, kind="stable")[
            :, :k
        ].tolist()
        values = x[list(MODEL_INPUTS)].to_numpy("float64")
        return [
            [
                FeatureContribution(
                    feature=MODEL_INPUTS[j],
                    value=None
                    if MODEL_INPUTS[j].endswith(MONEY_SUFFIX)
                    else round(float(values[i, j]), DIGITS),
                    shap=round(float(shap[i, j]), DIGITS),
                )
                for j in row
            ]
            for i, row in enumerate(top)
        ]
