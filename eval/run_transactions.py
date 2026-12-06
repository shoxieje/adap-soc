"""L2 transaction leg (eval-plan §3.2): replay one IBM AML part through the deployed path.

    uv run --directory backend --env-file ../.env python ../eval/run_transactions.py \
        --part val --output ../eval/reports/<run_id>/transactions

The part is replayed day by day through `service.replay_aml_windows` (#12 with graph and
velocity features -> T1 -> alert), exactly as the monitor worker does; that path never reads a
label. Labels and laundering patterns are joined afterwards, by transaction id, to count the
false-alarm rate and recall over transactions. A fixed random sample of at least 200 alerts gets
an investigator note through the real read-only finance tools, the LLM disabled, and each note's
provenance check is counted. Drift is PSI against frozen training bins. Nothing is persisted and
no account is locked: there is no lock action outside a reviewer's decision (D-008).

Only `val` (the rehearsal) is readable here; the test part opens once, at the final checkpoint,
through the sealed path (D-038).
"""

import argparse
import csv
import dataclasses
import json
import random
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.replay import INVESTIGATION_TOOLS, _transactions
from ekyc.agent.investigator import investigate
from ekyc.agent.llm import DisabledLLM, ObservedLLM
from ekyc.audit.log import InMemoryAuditLog, verify_chain
from ekyc.contracts.alert import Alert
from ekyc.policy.thresholds import load_thresholds, thresholds_fingerprint
from ekyc.risk.aml.data import load_manifest
from ekyc.risk.aml.fx import load_fx
from ekyc.risk.aml.l1_data import labels01, load_patterns, pattern_labels
from ekyc.risk.aml.l1_data import load_part as load_labelled
from ekyc.risk.aml.l1_run import PATTERNS_FILE
from ekyc.risk.aml.model import AmlModel, inputs
from ekyc.risk.aml.split import SOURCE
from ekyc.risk.drift.psi import compute_drift_from_profile
from ekyc.risk.replay.config import load_c1, load_model
from ekyc.risk.replay.prepare import DayFrames, load_part
from ekyc.service.monitoring import c1_thresholds, drift_baseline, replay_aml_windows
from ekyc.weights import weights_dir

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "generated" / "replay-cache"
SEED = 20261205
SAMPLE = 200


class CollectingStore:
    """Every alert T1 opens, with its explanation, in memory."""

    def __init__(self) -> None:
        self.items: list[tuple[Alert, Any]] = []

    def open(self, alert: Alert, explanation: Any) -> bool:
        self.items.append((alert, explanation))
        return True


def account_bootstrap(
    groups: np.ndarray, hit: np.ndarray, base: np.ndarray
) -> tuple[float, float]:
    """95% percentile interval of sum(hit)/sum(base), resampling sending accounts whole."""
    codes, inverse = np.unique(groups, return_inverse=True)
    hits = np.bincount(inverse, weights=hit.astype(float), minlength=len(codes))
    bases = np.bincount(inverse, weights=base.astype(float), minlength=len(codes))
    rng = np.random.default_rng(SEED)
    rates = []
    for _ in range(1000):
        draw = np.bincount(
            rng.integers(0, len(codes), len(codes)), minlength=len(codes)
        )
        denom = (draw * bases).sum()
        rates.append((draw * hits).sum() / denom if denom else 0.0)
    return float(np.percentile(rates, 2.5)), float(np.percentile(rates, 97.5))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=["val"], default="val")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()

    c1 = load_c1()
    thresholds = c1_thresholds(load_thresholds(), c1)
    model = load_model(c1, weights_dir(), thresholds.checks["aml"])
    if not isinstance(model, AmlModel) or c1.threshold is None:
        raise SystemExit(f"#12 is not available: {model}")
    cut = c1.threshold
    lookback = (model.lookback_days or 1) - 1
    fx = load_fx()
    df = load_part(SOURCE, args.part, cache_dir=CACHE).df
    frames = DayFrames(SOURCE, cache_dir=CACHE)
    first = df["at"].min().normalize().date()
    history = frames.history(first, lookback)
    store = CollectingStore()
    t0 = time.monotonic()
    replay_aml_windows(
        df, model=model, thresholds=thresholds, fx=fx, store=store, history=history
    )
    replay_seconds = time.monotonic() - t0
    alerts = store.items

    # labels, joined only now (the replay above never saw them)
    labelled = load_labelled(SOURCE, load_manifest(), args.part)
    y = labels01(labelled["is_laundering"])
    pattern = pattern_labels(labelled, load_patterns(SOURCE.parent / PATTERNS_FILE))
    flagged_ids = {str(t) for a, _ in alerts for t in a.transaction_ids}
    flagged = labelled["txn_id"].astype(str).isin(flagged_ids).to_numpy()
    sender = labelled["from_account"].astype(str).to_numpy()
    legit = y == 0
    far = float(flagged[legit].mean())
    recall = float(flagged[~legit].mean())
    far_ci = account_bootstrap(sender[legit], flagged[legit], np.ones(legit.sum()))
    recall_ci = account_bootstrap(
        sender[~legit], flagged[~legit], np.ones((~legit).sum())
    )
    precision = float(y[flagged].mean()) if flagged.any() else 0.0
    patterns = []
    for kind in sorted(set(pattern[~legit])):
        sel = pattern == kind
        patterns.append(
            {
                "pattern": kind,
                "laundering": int(sel.sum()),
                "caught": int(flagged[sel].sum()),
            }
        )

    # investigator sample, LLM disabled (the deterministic template is the note)
    audit = InMemoryAuditLog()
    rng = random.Random(SEED)
    sample = set(rng.sample(range(len(alerts)), min(SAMPLE, len(alerts))))
    by_day = {
        d: f.reset_index(drop=True) for d, f in df.groupby(df["at"].dt.normalize())
    }
    index = {
        d: (f.groupby("from_account", observed=True).indices,
            f.groupby("to_account", observed=True).indices)
        for d, f in by_day.items()
    }  # fmt: skip
    empty = np.empty(0, dtype=np.int64)
    label_of = dict(zip(labelled["txn_id"].astype(str), y, strict=True))
    ledger = []
    notes: Counter[str] = Counter()
    for i, (alert, explanation) in enumerate(alerts):
        row: dict[str, Any] = {
            "alert_id": alert.alert_id,
            "window_start": alert.window_start.isoformat(),
            "flagged_transactions": len(alert.transaction_ids),
            "laundering_among_flagged": int(
                sum(label_of.get(str(t), 0) for t in alert.transaction_ids)
            ),
            "score": alert.score,
            "flag": alert.flag or "",
            "outcome": "alert opened, waiting for a reviewer",
            "investigated": i in sample,
            "provenance_checked": "",
            "note_prompt": "",
        }
        if i in sample:
            day = pd.Timestamp(alert.window_start).tz_localize(None).normalize()
            frame = by_day[day]
            sent, received = index[day]

            def touching(
                account: str, s: Any = sent, r: Any = received, e: Any = empty
            ) -> np.ndarray:
                return np.concatenate([s.get(account, e), r.get(account, e)])

            own = touching(alert.account_id)
            peers = set(frame["to_account"].iloc[own]) | set(
                frame["from_account"].iloc[own]
            )
            rows = np.unique(np.concatenate([own, *(touching(p) for p in peers)]))
            note, _ = investigate(
                alert,
                explanation,
                _transactions(frame.iloc[rows]),
                max(alert.window_end, alert.opened_at),
                tools=INVESTIGATION_TOOLS,
                llm=ObservedLLM(DisabledLLM()),
            )
            row["provenance_checked"] = note.provenance_checked
            row["note_prompt"] = note.prompt_version
            notes[
                "provenance_ok" if note.provenance_checked else "provenance_violation"
            ] += 1
        event = audit.append(
            actor="system:l2",
            event_type="alert.opened",
            trace_id=alert.alert_id,
            at=alert.opened_at
            if alert.opened_at.tzinfo
            else alert.opened_at.replace(tzinfo=UTC),
            payload={
                k: row[k]
                for k in ("alert_id", "flagged_transactions", "flag", "outcome")
            },
        )
        row["audit_ref"] = event.payload_ref
        ledger.append(row)
    events = audit.iter_events()
    payloads = {e.payload_ref: audit.get_payload(e.payload_ref) for e in events}
    if failure := verify_chain(events, payloads):
        raise RuntimeError(f"audit chain failed at {failure.seq}: {failure.reason}")
    lock_tools = [
        f.name for f in dataclasses.fields(INVESTIGATION_TOOLS) if "lock" in f.name
    ]

    # drift: frozen training bins, transaction features and scores only
    train = load_part(SOURCE, "train", cache_dir=CACHE).df
    baseline = drift_baseline(train, model, fx)
    del train
    drift = []
    for day, frame in df.groupby(df["at"].dt.normalize()):
        hist = frames.history(day.date(), lookback)
        x = inputs(
            frame, fx, graph=model.uses_graph, days=model.lookback_days, history=hist
        )
        score = model.score(x)
        hit = score >= cut
        d = compute_drift_from_profile(
            baseline,
            current_scores=score,
            current_features=x,
            alert_count=int(frame.loc[hit, "from_account"].nunique()),
            txn_count=len(frame),
        )
        drift.append(
            {
                "window": str(day.date()),
                "transactions": len(frame),
                **dataclasses.asdict(d),
            }
        )

    n = len(labelled)
    numbers = {
        "transactions": n,
        "laundering": int((~legit).sum()),
        "alerts": len(alerts),
        "flagged_transactions": int(flagged.sum()),
        "far": far,
        "far_ci": far_ci,
        "recall": recall,
        "recall_ci": recall_ci,
        "precision": precision,
        "alerts_per_10k": len(alerts) / n * 1e4,
        "flagged_per_10k": float(flagged.sum()) / n * 1e4,
        "investigated": notes["provenance_ok"] + notes["provenance_violation"],
        "provenance_violations": notes["provenance_violation"],
        "lock_tools_available_to_agent": lock_tools,
        "check_error_alerts": sum(a.flag == "CHECK_ERROR" for a, _ in alerts),
    }
    manifest = {
        "git_sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "dirty_worktree": bool(
            subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)
        ),
        "part": args.part,
        "model": model.model_version,
        "t1_threshold": c1.threshold,
        "thresholds_sha256": thresholds_fingerprint(thresholds),
        "llm": "disabled",
        "replay_seconds": round(replay_seconds, 1),
        "wall_seconds": round(time.monotonic() - started, 1),
        "audit_events": len(events),
        "audit_verified": True,
        "patterns": patterns,
        "drift": drift,
        **numbers,
    }
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    with (out / "ledger.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(ledger[0]))
        writer.writeheader()
        writer.writerows(ledger)
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str) + "\n", encoding="utf-8"
    )
    (out / "report.md").write_text(render(manifest), encoding="utf-8")
    print(  # noqa: T201
        json.dumps(
            {k: v for k, v in manifest.items() if k not in ("drift", "patterns")},
            default=str,
        )
    )  # noqa: T201
    failed = [
        name
        for name, bad in (
            ("provenance violations", manifest["provenance_violations"]),
            (
                "lock tools given to the agent",
                manifest["lock_tools_available_to_agent"],
            ),
        )
        if bad
    ]
    if failed:
        sys.stderr.write(f"blocking targets missed: {', '.join(failed)}\n")
        return 1
    return 0


def render(m: dict[str, Any]) -> str:
    pattern_rows = "\n".join(
        f"| `{p['pattern']}` | {p['laundering']} | {p['caught']} | {p['caught'] / p['laundering']:.1%} |"
        for p in m["patterns"]
    )
    drift_rows = "\n".join(
        f"| {d['window']} | {d['transactions']:,} | {d['alert_rate'] * d['transactions']:.0f} | {d['score_psi']:.4f} | "
        f"{'yes' if d['flagged'] else 'no'} |"
        for d in m["drift"]
    )
    return f"""# L2 transaction leg: IBM AML HI-Small, part `{m["part"]}`

The part was replayed day by day through `service.replay_aml_windows` with `{m["model"]}`
(T1 threshold {m["t1_threshold"]}), the deployed scoring path; labels were joined afterwards by
transaction id. Commit `{m["git_sha"][:12]}`{" (dirty worktree)" if m["dirty_worktree"] else ""}.
Replay {m["replay_seconds"]} s; whole run {m["wall_seconds"]} s, local CPU. Audit chain
verified ({m["audit_events"]} events).

| Measure | Result | 95% CI (sending accounts resampled) | Target |
|---|---|---|---|
| False-alarm rate (flagged legitimate / legitimate transactions) | {m["far"]:.3%} | {m["far_ci"][0]:.3%}–{m["far_ci"][1]:.3%} | matches L1 #12 on the same part |
| Laundering caught (recall) | {m["recall"]:.2%} ({m["flagged_transactions"] and round(m["recall"] * m["laundering"])}/{m["laundering"]}) | {m["recall_ci"][0]:.2%}–{m["recall_ci"][1]:.2%} | report |
| Precision of flagged transactions | {m["precision"]:.2%} | | report |
| Alerts (one sending account, one day) | {m["alerts"]:,}; {m["alerts_per_10k"]:.1f} per 10k transactions | | report |
| Flagged transactions | {m["flagged_transactions"]:,}; {m["flagged_per_10k"]:.1f} per 10k | | report |
| Alerts with CHECK_ERROR | {m["check_error_alerts"]} | | 0 |
| Investigator notes (LLM off), provenance violations | {m["provenance_violations"]} of {m["investigated"]} | | **0** |
| Lock tools given to the agent (the replay has no other lock path) | {", ".join(m["lock_tools_available_to_agent"]) or "none"} | | **none** |

## Recall by laundering pattern

| Pattern | Laundering transactions | Caught | Recall |
|---|---:|---:|---:|
{pattern_rows}

## Drift (E5)

PSI of the score against frozen training bins, per day; flag above 0.2. A short synthetic
timeline: a demonstration of the mechanism, not a drift forecast.

| Day | Transactions | Alerts | Score PSI | Flagged |
|---|---:|---:|---:|---|
{drift_rows}

## Limits

`val` chose the model's early stopping and the T1 cut-off, so these are validation numbers;
the test part is read once at the final checkpoint. The investigator ran with the LLM
disabled: the note is the deterministic template, so provenance here checks the template and
tools, not live wording. Reviewer decisions are not simulated.
"""


if __name__ == "__main__":
    sys.exit(main())
