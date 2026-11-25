"""Unit tests for deterministic PSI drift computation."""

import math

import numpy as np
import pandas as pd

from ekyc.risk.drift.psi import (
    PSI_FLAG_THRESHOLD,
    build_bin_profile,
    compute_day_drift,
    compute_drift_from_profile,
    compute_psi,
)


def test_identical_distributions_produce_zero_psi_and_not_flagged() -> None:
    rng = np.random.default_rng(0)
    scores = rng.uniform(0.0, 1.0, size=500)
    feats = pd.DataFrame(
        {
            "amount_usd_equiv": rng.lognormal(mean=4.0, sigma=1.0, size=500),
            "from_out_degree": rng.integers(1, 10, size=500).astype(float),
        }
    )

    summary = compute_day_drift(
        baseline_scores=scores,
        current_scores=scores,
        baseline_features=feats,
        current_features=feats,
        feature_names=("amount_usd_equiv", "from_out_degree"),
        alert_count=5,
        txn_count=500,
    )
    assert math.isclose(summary.score_psi, 0.0, abs_tol=1e-12)
    assert all(
        math.isclose(v, 0.0, abs_tol=1e-12) for v in summary.feature_psi.values()
    )
    assert summary.flagged is False
    assert summary.flagged_features == []
    assert math.isclose(summary.alert_rate, 0.01)


def test_shifted_distribution_flags_psi_above_threshold_and_matches_profile() -> None:
    rng = np.random.default_rng(42)
    base_scores = rng.normal(loc=0.2, scale=0.05, size=500)
    curr_scores = rng.normal(loc=0.65, scale=0.05, size=500)
    base_feats = pd.DataFrame({"amount_usd_equiv": rng.normal(100.0, 10.0, size=500)})
    curr_feats = pd.DataFrame({"amount_usd_equiv": rng.normal(500.0, 10.0, size=500)})

    direct = compute_day_drift(
        baseline_scores=base_scores,
        current_scores=curr_scores,
        baseline_features=base_feats,
        current_features=curr_feats,
        feature_names=("amount_usd_equiv",),
        alert_count=25,
        txn_count=500,
    )
    profile = build_bin_profile(
        base_scores, base_feats, feature_names=("amount_usd_equiv",)
    )
    via_profile = compute_drift_from_profile(
        profile,
        current_scores=curr_scores,
        current_features=curr_feats,
        alert_count=25,
        txn_count=500,
    )

    assert direct == via_profile
    assert direct.score_psi > PSI_FLAG_THRESHOLD
    assert direct.feature_psi["amount_usd_equiv"] > PSI_FLAG_THRESHOLD
    assert direct.flagged is True
    assert direct.flagged_features == ["amount_usd_equiv"]


def test_constant_and_empty_inputs_never_produce_nan() -> None:
    assert compute_psi([], []) == 0.0
    assert compute_psi([0.5, 0.5, 0.5], [0.5, 0.5]) == 0.0
    assert math.isfinite(compute_psi([0.5] * 20, [0.9] * 20))


def test_zero_inflated_feature_detects_shift_and_scores_zero_when_unchanged() -> None:
    rng = np.random.default_rng(7)
    baseline = np.concatenate([np.zeros(950), rng.uniform(1.0, 10.0, size=50)])
    shifted = np.concatenate([np.zeros(500), rng.uniform(1.0, 10.0, size=500)])
    unchanged = np.concatenate([np.zeros(950), rng.uniform(1.0, 10.0, size=50)])

    assert compute_psi(baseline, shifted) > PSI_FLAG_THRESHOLD
    assert math.isclose(compute_psi(baseline, baseline), 0.0, abs_tol=1e-12)
    assert compute_psi(baseline, unchanged) < 0.05
