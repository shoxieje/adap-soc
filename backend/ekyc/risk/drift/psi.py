"""Deterministic Population Stability Index (PSI) drift monitor (E5, PSI > 0.2)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd

PSI_FLAG_THRESHOLD = 0.2
EPS = 1e-6
DEFAULT_BINS = 10
DRIFT_FEATURES: tuple[str, ...] = (
    "amount_usd_equiv",
    "from_out_degree",
    "from_fan_out",
    "to_fan_in",
    "from_n_txns",
)


def _finite_1d(
    values: Sequence[float] | npt.NDArray[np.float64],
) -> npt.NDArray[np.float64]:
    arr = np.asarray(values, dtype="float64").ravel()
    return arr[np.isfinite(arr)]


def make_bin_edges(
    baseline: Sequence[float] | npt.NDArray[np.float64], *, bins: int = DEFAULT_BINS
) -> list[float]:
    """Compute deduplicated finite interior quantile edges from `baseline`."""
    arr = _finite_1d(baseline)
    if arr.size == 0 or bins < 2:
        return []
    lo = float(arr.min()) + 0.0
    if float(np.count_nonzero(arr == lo)) / arr.size >= 1.0 / bins:
        edge0 = np.array([np.nextafter(lo, np.inf)], dtype="float64")
        above = arr[arr > lo]
        if above.size > 0 and bins > 2:
            tail_q = np.linspace(0.0, 1.0, bins)[1:-1]
            edges = np.unique(np.concatenate((edge0, np.quantile(above, tail_q))))
        else:
            edges = edge0
    else:
        quantiles = np.linspace(0.0, 1.0, bins + 1)[1:-1]
        edges = np.unique(np.quantile(arr, quantiles))
    return [float(x) for x in edges.tolist() if np.isfinite(x)]


def bin_counts(
    values: Sequence[float] | npt.NDArray[np.float64], edges: Sequence[float]
) -> list[int]:
    """Bucket `values` against `[-inf, *edges, +inf]` so extreme tail values never drop."""
    arr = _finite_1d(values)
    bounds = np.concatenate(
        (
            np.array([-np.inf], dtype="float64"),
            np.asarray(edges, dtype="float64"),
            np.array([np.inf], dtype="float64"),
        )
    )
    counts, _ = np.histogram(arr, bins=bounds)
    return [int(c) for c in counts.tolist()]


def psi_from_counts(
    baseline_counts: Sequence[int], current_counts: Sequence[int]
) -> float:
    """Compute epsilon-smoothed PSI between aligned baseline and current bin counts."""
    if len(baseline_counts) != len(current_counts):
        raise ValueError("baseline_counts and current_counts must have equal length")
    b = np.asarray(baseline_counts, dtype="float64")
    c = np.asarray(current_counts, dtype="float64")
    if len(b) <= 1 or b.sum() <= 0 or c.sum() <= 0:
        return 0.0
    b_p = np.maximum(b / b.sum(), EPS)
    b_p = b_p / b_p.sum()
    c_p = np.maximum(c / c.sum(), EPS)
    c_p = c_p / c_p.sum()
    return float(np.sum((c_p - b_p) * np.log(c_p / b_p)))


def compute_psi(
    baseline: Sequence[float] | npt.NDArray[np.float64],
    current: Sequence[float] | npt.NDArray[np.float64],
    *,
    bins: int = DEFAULT_BINS,
) -> float:
    """Population Stability Index between `baseline` and `current` continuous values."""
    edges = make_bin_edges(baseline, bins=bins)
    return psi_from_counts(bin_counts(baseline, edges), bin_counts(current, edges))


def build_bin_profile(
    scores: Sequence[float] | npt.NDArray[np.float64],
    features: pd.DataFrame | None = None,
    *,
    feature_names: Sequence[str] = DRIFT_FEATURES,
    bins: int = DEFAULT_BINS,
) -> dict[str, Any]:
    """Build a JSONB-safe baseline bin profile for score and key input features."""
    score_edges = make_bin_edges(scores, bins=bins)
    feat_profiles: dict[str, dict[str, Any]] = {}
    if features is not None:
        for name in feature_names:
            if name not in features.columns:
                continue
            vals = features[name].to_numpy("float64")
            edges = make_bin_edges(vals, bins=bins)
            feat_profiles[name] = {
                "edges": edges,
                "counts": bin_counts(vals, edges),
            }
    return {
        "score": {"edges": score_edges, "counts": bin_counts(scores, score_edges)},
        "features": feat_profiles,
    }


@dataclass(frozen=True)
class DriftSummary:
    score_psi: float
    feature_psi: dict[str, float]
    alert_rate: float
    flagged: bool
    flagged_features: list[str]


def compute_day_drift(
    *,
    baseline_scores: Sequence[float] | npt.NDArray[np.float64],
    current_scores: Sequence[float] | npt.NDArray[np.float64],
    baseline_features: pd.DataFrame | None = None,
    current_features: pd.DataFrame | None = None,
    feature_names: Sequence[str] = DRIFT_FEATURES,
    alert_count: int,
    txn_count: int,
    bins: int = DEFAULT_BINS,
    threshold: float = PSI_FLAG_THRESHOLD,
) -> DriftSummary:
    """Compute score and per-feature PSI directly from baseline and current arrays."""
    profile = build_bin_profile(
        baseline_scores,
        baseline_features,
        feature_names=feature_names,
        bins=bins,
    )
    return compute_drift_from_profile(
        profile,
        current_scores=current_scores,
        current_features=current_features,
        alert_count=alert_count,
        txn_count=txn_count,
        threshold=threshold,
    )


def compute_drift_from_profile(
    baseline_profile: dict[str, Any],
    *,
    current_scores: Sequence[float] | npt.NDArray[np.float64],
    current_features: pd.DataFrame | None = None,
    alert_count: int,
    txn_count: int,
    threshold: float = PSI_FLAG_THRESHOLD,
) -> DriftSummary:
    """Compare current day scores and features against a stored Day-1 `bin_profile`."""
    score_entry = baseline_profile.get("score", {})
    score_edges = score_entry.get("edges", [])
    score_counts = score_entry.get("counts", [])
    score_psi = psi_from_counts(score_counts, bin_counts(current_scores, score_edges))

    feature_psi: dict[str, float] = {}
    if current_features is not None:
        for name, spec in baseline_profile.get("features", {}).items():
            if name not in current_features.columns:
                continue
            vals = current_features[name].to_numpy("float64")
            feature_psi[name] = psi_from_counts(
                spec["counts"], bin_counts(vals, spec["edges"])
            )

    flagged_features = [k for k, v in feature_psi.items() if v > threshold]
    flagged = score_psi > threshold or bool(flagged_features)
    alert_rate = alert_count / txn_count if txn_count > 0 else 0.0
    return DriftSummary(
        score_psi=score_psi,
        feature_psi=feature_psi,
        alert_rate=alert_rate,
        flagged=flagged,
        flagged_features=flagged_features,
    )
