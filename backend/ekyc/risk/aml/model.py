"""#12 scorer: the trained XGBoost and its TreeSHAP, loaded only if it is the pinned file.

A model is a run directory `data/weights/aml-1/<run>/` holding `model.json` (XGBoost's JSON,
which loads without running code, D-038). `pinned(run, sha256)` is its `PinnedModel`, the one
loader every pinned model uses: `.get(t)` reads the file only when its SHA-256 is the pinned
one, and a missing, different or unreadable file raises `CheckFailure` (MODEL_MISSING,
MODEL_HASH_MISMATCH, MODEL_UNREADABLE), which becomes a `CheckResult` with status `error`,
never a pass.

Inputs are `MODEL_INPUTS`: the `window_features` columns and the `velocity_rules` columns,
all computed by the code training used. A model with the graph features (D-042) has the
`GRAPH_MODEL_INPUTS` instead, those columns and the `graph_features` ones; the model's own
file says which, and `inputs(..., graph=True)` builds them. Contributions are XGBoost's own TreeSHAP
(`pred_contribs`), in log-odds: the terms plus the bias add up to the model's margin.
"""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pandas as pd
import xgboost as xgb

from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.alert import FeatureContribution
from ekyc.io import file_sha256, write_once
from ekyc.risk.aml.features import FEATURES, window_features
from ekyc.risk.aml.fx import usd_amounts
from ekyc.risk.aml.graph_features import GRAPH_FEATURES, graph_features
from ekyc.risk.aml.rules import RULES, velocity_rules

MODEL_INPUTS: tuple[str, ...] = (*FEATURES, *RULES)
GRAPH_MODEL_INPUTS: tuple[str, ...] = (*MODEL_INPUTS, *GRAPH_FEATURES)
MODEL_FILE = "model.json"
MONEY_SUFFIX = "_usd_equiv"  # an amount through fx_v1: its value never leaves the model
DIGITS = 6  # contributions are rounded to this many decimals, so the text never wobbles
NTHREAD = 4  # fixed, so a rerun on another machine builds and scores the same trees


def inputs(
    part: pd.DataFrame, fx: dict[str, Decimal], *, graph: bool = False
) -> pd.DataFrame:
    """The `MODEL_INPUTS` of each transaction of `part` (whole windows), in `part`'s order:
    the one place the features are built, for training and for replay. With `graph`, the
    `GRAPH_MODEL_INPUTS`: the same columns, then the graph features."""
    usd = usd_amounts(part, fx)
    frames = [window_features(part, usd), velocity_rules(part, usd)]
    if graph:
        frames.append(graph_features(part))
    return pd.concat(frames, axis=1)[
        list(GRAPH_MODEL_INPUTS if graph else MODEL_INPUTS)
    ]


def save(booster: xgb.Booster, run_dir: Path) -> str:
    """Write `model.json` into a new run directory; returns the file's SHA-256."""
    data = bytes(booster.save_raw("json"))
    run_dir.mkdir(parents=True, exist_ok=False)  # a run is never overwritten
    model_path = run_dir / MODEL_FILE
    write_once(model_path, data)
    return file_sha256(model_path)


def _read(path: Path, model_version: str) -> AmlModel:
    """The loader `pinned` hands `PinnedModel`: any failure here is MODEL_UNREADABLE."""
    booster = xgb.Booster()
    booster.load_model(bytearray(path.read_bytes()))
    booster.set_param("nthread", str(NTHREAD))
    if booster.feature_names not in (list(MODEL_INPUTS), list(GRAPH_MODEL_INPUTS)):
        raise ValueError(
            "the model's inputs are not MODEL_INPUTS or GRAPH_MODEL_INPUTS"
        )
    return AmlModel(booster, model_version)


def pinned(run: str, sha256: str, *, root: Path | None = None) -> PinnedModel[AmlModel]:
    """The #12 model of `run` ("<model id>/<run>", e.g. "aml-1/r02"), pinned by `sha256`,
    under `root` (default `weights_dir()`)."""
    model_id, name = run.split("/")
    return PinnedModel(
        model_id, name, MODEL_FILE, sha256, lambda path: _read(path, run), root=root
    )


@dataclass(frozen=True)
class AmlModel:
    booster: xgb.Booster
    model_version: str  # "<model id>/<run>", e.g. "aml-1/r01"

    @property
    def names(self) -> tuple[str, ...]:
        """The model's inputs, in its own order: `MODEL_INPUTS` or `GRAPH_MODEL_INPUTS`."""
        return tuple(self.booster.feature_names or MODEL_INPUTS)

    @property
    def uses_graph(self) -> bool:
        return self.names == GRAPH_MODEL_INPUTS

    def _matrix(self, x: pd.DataFrame) -> xgb.DMatrix:
        missing = [c for c in self.names if c not in x.columns]
        if missing:
            raise ValueError(f"missing inputs: {', '.join(missing)}")
        values = x[list(self.names)].to_numpy("float32")
        if not np.isfinite(values).all():
            raise ValueError(
                "non-finite value (NaN or inf) in the inputs: a feature is never missing or infinite"
            )
        return xgb.DMatrix(values, feature_names=list(self.names))

    def score(self, x: pd.DataFrame) -> npt.NDArray[np.float64]:
        """The probability of laundering, one per row, in `x`'s order."""
        return np.asarray(self.booster.predict(self._matrix(x)), dtype="float64")

    def contributions(self, x: pd.DataFrame) -> npt.NDArray[np.float64]:
        """TreeSHAP in log-odds: one column per input of the model (`names`) then the bias."""
        return np.asarray(
            self.booster.predict(self._matrix(x), pred_contribs=True), dtype="float64"
        )

    def top_contributions(
        self, x: pd.DataFrame, k: int = 5
    ) -> list[list[FeatureContribution]]:
        """For each row the `k` largest terms by size; equal sizes keep the model's input order."""
        shap = self.contributions(x)[:, :-1]
        top: list[list[int]] = np.argsort(-np.abs(shap), axis=1, kind="stable")[
            :, :k
        ].tolist()
        values = x[list(self.names)].to_numpy("float64")
        return [
            [
                FeatureContribution(
                    feature=self.names[j],
                    value=None
                    if self.names[j].endswith(MONEY_SUFFIX)
                    else round(float(values[i, j]), DIGITS),
                    shap=round(float(shap[i, j]), DIGITS),
                )
                for j in row
            ]
            for i, row in enumerate(top)
        ]
