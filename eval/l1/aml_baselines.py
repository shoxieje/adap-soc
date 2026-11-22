"""AML-1 reproduction + B1 baseline, eval-plan §2 #12 metrics.

Val figures go to stdout and val.json. Test figures go to test.sealed.json only, never printed:
the test part is read once the person says so.

    cd p163-main/backend && uv run python ../../aml_eval.py <out_dir>
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from ekyc.eval.metrics import (
    at_threshold,
    bootstrap_ci,
    false_alarm_rate_at_recall,
    recall_at_false_alarm_rate,
)
from ekyc.risk.aml.data import load_hismall, load_manifest, rows_in
from ekyc.risk.aml.fx import fx_sha256, load_fx
from ekyc.risk.aml.model import AmlModel, inputs
from ekyc.risk.aml.rules import RULES
from ekyc.risk.aml.split import SOURCE
from ekyc.risk.aml.train import FALSE_ALARM_RATE, run

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
PATTERNS = SOURCE.parent / "HI-Small_Patterns.txt"
SEED = 20261122


def aucpr(y: np.ndarray, s: np.ndarray) -> float:
    """Average precision (step-wise PR-AUC, sklearn's definition), ties grouped."""
    order = np.argsort(-s, kind="stable")
    s, y = s[order], y[order].astype(bool)
    last = np.r_[np.flatnonzero(np.diff(s)), len(s) - 1]  # end of each tie group
    tp = np.cumsum(y)[last]
    fp = (last + 1) - tp
    precision = tp / (tp + fp)
    recall = tp / y.sum()
    return float(np.sum(np.diff(np.r_[0.0, recall]) * precision))


def patterns(df: pd.DataFrame) -> pd.Series:
    """Laundering pattern per txn_id from the patterns file; the rest 'unpatterned'."""
    rows, kind = [], None
    for line in PATTERNS.read_text().splitlines():
        if line.startswith("BEGIN"):
            kind = line.split("-", 1)[1].split(":")[0].strip()
        elif line.startswith("END") or not line.strip():
            continue
        else:
            f = line.split(",")
            rows.append((f[0], f"{f[1]}/{f[2]}", f"{f[3]}/{f[4]}", f[7], kind))
    p = pd.DataFrame(rows, columns=["at", "from_account", "to_account", "amount_paid", "pattern"])
    p["at"] = pd.to_datetime(p["at"], format="%Y/%m/%d %H:%M")
    key = ["at", "from_account", "to_account", "amount_paid"]
    m = df[key + ["txn_id"]].merge(p.drop_duplicates(key), on=key, how="left")
    return m.set_index("txn_id")["pattern"].fillna("unpatterned")


def report(name, part, frame, score, threshold, pat):
    y = frame["is_laundering"].to_numpy().astype(int)
    groups = frame["from_account"].to_numpy()
    op = at_threshold(y, score, threshold)
    flagged = score >= threshold
    days = frame["at"].dt.floor("D")
    alerts = frame.loc[flagged, ["from_account"]].assign(d=days[flagged]).drop_duplicates()
    tp, fp = int((flagged & (y == 1)).sum()), int((flagged & (y == 0)).sum())
    f1 = 2 * tp / (2 * tp + fp + (y.sum() - tp))
    ci = {
        k: bootstrap_ci(fn, y, score, seed=SEED, groups=groups, resamples=1000)
        for k, fn in {
            "recall": lambda yy, ss: float((ss[yy] >= threshold).mean()),
            "false_alarm_rate": lambda yy, ss: float((ss[~yy] >= threshold).mean()),
            "precision": lambda yy, ss: float(
                (yy & (ss >= threshold)).sum() / max(1, (ss >= threshold).sum())
            ),
        }.items()
    }
    pats = pat.loc[frame["txn_id"]].to_numpy()
    per_pattern = {
        k: {"laundering": int(((pats == k) & (y == 1)).sum()),
            "caught": int(((pats == k) & (y == 1) & flagged).sum())}
        for k in sorted(set(pats[y == 1]))
    }
    r80 = false_alarm_rate_at_recall(y, score, 0.8)
    f1pc = recall_at_false_alarm_rate(y, score, 0.01)
    return {
        "model": name,
        "part": part,
        "rows": len(y),
        "laundering": int(y.sum()),
        "pr_auc": aucpr(y, score),
        "threshold": threshold,
        "at_threshold": {
            "recall": op.recall,
            "false_alarm_rate": op.false_alarm_rate,
            "precision": op.precision,
            "flagged": op.flagged,
            "f1": f1,
            "ci95": {k: [c.lower, c.upper] for k, c in ci.items()},
        },
        "alerts_per_10k": 1e4 * len(alerts) / len(y),
        "far_at_recall_80": r80.false_alarm_rate,
        "recall_at_far_1pct": f1pc.recall,
        "per_pattern": per_pattern,
    }


def main() -> None:
    df = load_hismall(SOURCE)
    manifest = load_manifest()
    fx = load_fx()
    pat = patterns(df)
    parts = {p: rows_in(df, manifest, p) for p in ("val", "test")}
    x = {p: inputs(f, fx) for p, f in parts.items()}
    results = {"val": [], "test": []}
    for power in (1.0, 0.5):  # AML-1 r01 and r02 configs
        run_dir = run(df, manifest, fx=fx, out_root=OUT / "weights", git_sha="e984927",
                      fx_sha256=fx_sha256(), spw_power=power)
        man = json.loads((run_dir / "manifest.json").read_text())
        model = AmlModel.load(run_dir, man["model_sha256"])
        thr = man["val"]["operating_point"]["threshold"]
        name = f"AML-1 spw^{power} ({run_dir.name}, best it {man['best_iteration']})"
        for p in ("val", "test"):
            results[p].append(report(name, p, parts[p], model.score(x[p]), thr, pat))
    # B1: velocity rules only. Score = number of rules hit; operating points k>=1, k>=2.
    for k in (1, 2):
        for p in ("val", "test"):
            s = x[p][list(RULES)].sum(axis=1).to_numpy().astype(float)
            results[p].append(report(f"B1 rules >= {k}", p, parts[p], s, float(k), pat))
    (OUT / "val.json").write_text(json.dumps(results["val"], indent=2))
    (OUT / "test.sealed.json").write_text(json.dumps(results["test"], indent=2))
    for r in results["val"]:
        a = r["at_threshold"]
        print(f"{r['model']:45s} PR-AUC {r['pr_auc']:.4f} thr {r['threshold']:.4f} "
              f"FAR {a['false_alarm_rate']:.4%} recall {a['recall']:.2%} "
              f"prec {a['precision'] or 0:.2%} F1 {a['f1']:.3f} "
              f"R@FAR1% {r['recall_at_far_1pct']:.2%} FAR@R80 {r['far_at_recall_80']:.2%}")
    print("target FAR", FALSE_ALARM_RATE)


if __name__ == "__main__":
    main()
