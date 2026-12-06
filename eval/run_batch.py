"""L2 onboarding leg: run the capture-backed synthetic applicant set through the real service.

    uv run --directory backend python ../eval/run_batch.py \
        --set ../data/generated/applicants-v2.0-validation --output ../eval/reports/<run_id>

Each applicant's capture attempts are ingested into an isolated, throwaway image store and run
through `ekyc.service.run_onboarding` with every check, the real OCR, the LLM disabled and an
in-memory duplicate gallery and attempt history. A RETAKE is answered with the next attempt, as
the app does. Writes ledger.csv, checks.jsonl, audit.jsonl, manifest.json and report.md
(eval-plan §3.1). Reviewer decisions are not simulated: the outcome is what policy does first.
"""

import argparse
import csv
import hashlib
import json
import os
import secrets
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from datetime import time as day_time
from functools import partial
from math import sqrt
from pathlib import Path
from typing import Any, Literal

import numpy as np
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, ConfigDict, Field

from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.agent.onboarding.planner import PLANNER_PROMPT_ID
from ekyc.audit.log import InMemoryAuditLog, verify_chain
from ekyc.capture.card import ingest_card
from ekyc.capture.images import check_image
from ekyc.checks.person.duplicate import Neighbour
from ekyc.checks.person.faces import cosine
from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.decision import Decision
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.eval.batch import count_session_attempt
from ekyc.policy.engine import DocumentRequest, evaluate
from ekyc.policy.thresholds import load_thresholds, thresholds_fingerprint
from ekyc.service.onboarding import run_onboarding
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref
from ekyc.trace import trace_scope

ROOT = Path(__file__).resolve().parents[1]
FPS = 10
SEED = 20261205
Outcome = Literal["GREEN", "AMBER", "RED", "RETAKE", "UNSUPPORTED", "UNCERTAIN"]
Attack = Literal[
    "genuine",
    "face_mismatch",
    "spoof",
    "forgery",
    "recapture",
    "blacklist",
    "duplicate",
    "brute_force",
    "id_rule_violation",
    "prompt_injection",
]
# eval-plan §3.1: rule-based attacks must be caught every time (blocking)
RULE_BASED = {
    "blacklist",
    "duplicate",
    "brute_force",
    "prompt_injection",
    "id_rule_violation",
}
OCR_FIELDS = ("id_number", "full_name", "dob", "sex", "place_of_origin", "expiry_date")


class Applicant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(pattern=r"^synthetic-[a-z0-9-]+$", max_length=64)
    attack_type: Attack
    variant: str
    group: str
    attempts: list[str] = Field(min_length=1)
    expected: Outcome
    acceptable: list[Outcome]
    expected_checks: dict[str, list[CheckStatus]]
    card_fields: dict[str, str]
    twin: str | None = None


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]+$")
    as_of: date
    seed: int
    split: Literal["validation", "final"]
    applicants: list[Applicant] = Field(min_length=1)


class Recorder:
    def __init__(self) -> None:
        self.results: dict[str, CheckResult] = {}

    def record(
        self,
        _inp: CheckInput,
        _cfg: CheckThreshold,
        result: CheckResult,
        *,
        trace_id: str,
    ) -> None:
        self.results[result.check] = result


class FieldSink:
    """OCR's fields for the current front, in memory (the app encrypts them in `cardfield`)."""

    def __init__(self) -> None:
        self.fields: dict[str, str] = {}

    def save(
        self, *, case_id: str, capture_id: str, fields: Any, confidences: Any
    ) -> None:
        self.fields = dict(fields)


class EvalFaceIndex:
    """Isolated exact-cosine gallery, discarded after the run."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], tuple[str, str | None, np.ndarray]] = {}

    def search_and_enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> Neighbour | None:
        near = max(
            (
                Neighbour(case, cosine(embedding, stored))
                for (model, _), (case, number, stored) in self.rows.items()
                if model == model_version
                and case != case_id
                and (id_number is None or number != id_number)
            ),
            key=lambda n: n.cosine,
            default=None,
        )
        self.rows[model_version, capture_id] = (case_id, id_number, embedding.copy())
        return near


def ingest(store: ImageStore, folder: Path) -> dict[str, str]:
    """One capture attempt, through the same ingest the upload routes use."""
    front = ingest_card(store, (folder / "front.jpg").read_bytes(), "front")
    back = ingest_card(store, (folder / "back.jpg").read_bytes(), "back")
    images = [
        check_image(p.read_bytes(), min_short_side=1)
        for p in sorted((folder / "face").glob("*.jpg"))
    ]
    frames = []
    for i, image in enumerate(images):
        ref = new_ref("img")
        store.put(ref, image.data)
        frames.append(LivenessFrame(t_ms=i * 1000 // FPS, image=ref))
    still = new_ref("img")
    store.put(still, images[-1].data)
    live = LivenessCapture(
        capture_id=new_capture_id(),
        session_nonce=f"l2-{new_capture_id()}",
        challenge=["straight"],
        still=still,
        frames=frames,
        decode_fps=FPS,
        duration_ms=len(frames) * 1000 // FPS,
        width=images[0].width,
        height=images[0].height,
    )
    save_capture(store, live)
    return {
        "card_front": front.capture_id,
        "card_back": back.capture_id,
        "liveness_capture": live.capture_id,
    }


def attempt_counter(history: dict[str, set[str]], case_id: str, id_number: str) -> int:
    return count_session_attempt(history, id_number, case_id)


def wilson(hit: int, total: int) -> tuple[float, float]:
    if total == 0:
        return 0.0, 0.0
    z = 1.959963984540054
    p = hit / total
    d = 1 + z * z / total
    c = (p + z * z / (2 * total)) / d
    m = z * sqrt((p * (1 - p) + z * z / (4 * total)) / total) / d
    return max(0.0, c - m), min(1.0, c + m)


def grouped_ci(hits: list[bool], groups: list[str]) -> tuple[float, float]:
    """Percentile bootstrap of a rate, resampling whole groups (eval-plan §1.1)."""
    by: dict[str, list[bool]] = defaultdict(list)
    for h, g in zip(hits, groups, strict=True):
        by[g].append(h)
    keys = sorted(by)
    sums = np.array([sum(by[k]) for k in keys], dtype=float)
    sizes = np.array([len(by[k]) for k in keys], dtype=float)
    rng = np.random.default_rng(SEED)
    draws = rng.integers(0, len(keys), size=(1000, len(keys)))
    rates = sums[draws].sum(axis=1) / sizes[draws].sum(axis=1)
    return float(np.percentile(rates, 2.5)), float(np.percentile(rates, 97.5))


def pct(hit: int, total: int) -> str:
    return f"{hit / total:.1%}" if total else "n/a"


def quantiles(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    return statistics.median(values), float(np.percentile(values, 95))


def execute(
    dataset: Dataset, root: Path, output: Path, dataset_sha256: str
) -> dict[str, Any]:
    applicants = {row.case_id: row for row in dataset.applicants}
    if len(applicants) != len(dataset.applicants):
        raise ValueError("case ids must be unique")
    thresholds = load_thresholds()
    audit = InMemoryAuditLog()
    face_index = EvalFaceIndex()
    history: dict[str, set[str]] = {}
    checkpointer = InMemorySaver(serde=onboarding_checkpoint_serializer())
    store = ImageStore(
        Path(os.environ["IMAGE_STORE_DIR"]), os.environ["IMAGE_STORE_KEY"]
    )
    cases: dict[str, dict[str, Any]] = {}
    finals: dict[str, tuple[list[CheckResult], int]] = {}
    check_rows: list[dict[str, Any]] = []
    started = time.monotonic()

    for n, row in enumerate(dataset.applicants, 1):
        sink = FieldSink()
        t0 = time.perf_counter()
        requests: list[str] = []
        recorder = Recorder()
        result: Decision | DocumentRequest | None = None
        for k, folder in enumerate(row.attempts):
            refs = ingest(store, root / folder)
            recorder = Recorder()
            with trace_scope() as trace_id:
                result = run_onboarding(
                    row.case_id,
                    as_of=dataset.as_of,
                    card_retakes=k,
                    refs=refs,
                    thresholds=thresholds,
                    checkpointer=checkpointer,
                    recorder=recorder,
                    face_index=face_index,
                    card_field_sink=sink,
                    read_card_fields=partial(getattr, sink, "fields"),
                    count_attempts=partial(attempt_counter, history, row.case_id),
                )
            if isinstance(result, Decision):
                break
            requests.append(result.kind)
        assert result is not None
        seconds = time.perf_counter() - t0
        checks = recorder.results
        actual = result.outcome if isinstance(result, Decision) else result.kind.upper()
        targeted = {
            name: checks[name].status if name in checks else "missing"
            for name in row.expected_checks
        }
        targeted_ok = all(
            targeted[name] in allowed for name, allowed in row.expected_checks.items()
        )
        rule_trace = [hit.model_dump(mode="json") for hit in result.rule_trace]
        event = audit.append(
            actor="system:l2",
            event_type="onboarding.evaluated",
            trace_id=trace_id,
            at=datetime.combine(dataset.as_of, day_time(), tzinfo=UTC),
            payload={
                "case_id": row.case_id,
                "outcome": actual,
                "rule_trace": rule_trace,
            },
        )
        ocr = sink.fields
        cases[row.case_id] = {
            "case_id": row.case_id,
            "attack_type": row.attack_type,
            "variant": row.variant,
            "group": row.group,
            "expected": row.expected,
            "acceptable": "|".join(row.acceptable),
            "actual": actual,
            "retakes": len(requests),
            "targeted_ok": targeted_ok,
            "targeted": json.dumps(targeted),
            "flags": "|".join(result.flags) if isinstance(result, Decision) else "",
            "ocr_exact": sum(ocr.get(f) == row.card_fields.get(f) for f in OCR_FIELDS),
            "ocr_match": json.dumps(
                {f: ocr.get(f) == row.card_fields.get(f) for f in OCR_FIELDS}
            ),
            "seconds": round(seconds, 3),
            "policy_version": result.policy_version,
            "rule_trace": json.dumps(rule_trace, ensure_ascii=False),
            "audit_ref": event.payload_ref,
        }
        if isinstance(result, Decision):
            finals[row.case_id] = (list(checks.values()), len(requests))
        for c in checks.values():
            check_rows.append(
                {
                    "case_id": row.case_id,
                    "check": c.check,
                    "status": c.status,
                    "score": c.score,
                    "reasons": c.reasons,
                    "latency_ms": c.latency_ms,
                    "model_version": c.model_version,
                }
            )
        print(  # noqa: T201
            f"{n}/{len(applicants)} {row.case_id} {row.attack_type}/{row.variant} "
            f"{actual} {seconds:.1f}s",
            flush=True,
        )

    events = audit.iter_events()
    payloads = {e.payload_ref: audit.get_payload(e.payload_ref) for e in events}
    if failure := verify_chain(events, payloads):
        raise RuntimeError(f"audit chain failed at {failure.seq}: {failure.reason}")

    output.mkdir(parents=True, exist_ok=False)
    with (output / "ledger.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(next(iter(cases.values()))))
        writer.writeheader()
        writer.writerows(cases.values())
    with (output / "checks.jsonl").open("w", encoding="utf-8") as file:
        file.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in check_rows)
    with (output / "audit.jsonl").open("w", encoding="utf-8") as file:
        for e in events:
            file.write(
                json.dumps(
                    {
                        "event": e.model_dump(mode="json"),
                        "payload": payloads[e.payload_ref],
                    }
                )
                + "\n"
            )

    summary = summarise(dataset, cases, finals, check_rows, thresholds)
    statuses: dict[str, Counter[str]] = defaultdict(Counter)
    versions: dict[str, set[str]] = defaultdict(set)
    for r in check_rows:
        statuses[r["check"]][r["status"]] += 1
        versions[r["check"]].add(r["model_version"])
    manifest = {
        "git_sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "dirty_worktree": bool(
            subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)
        ),
        "dataset": dataset.version,
        "dataset_sha256": dataset_sha256,
        "split": dataset.split,
        "as_of": dataset.as_of.isoformat(),
        "thresholds_sha256": thresholds_fingerprint(thresholds),
        "llm": "disabled",
        "planner_prompt": PLANNER_PROMPT_ID,
        "model_versions": {k: sorted(v) for k, v in sorted(versions.items())},
        "check_statuses": {k: dict(v) for k, v in sorted(statuses.items())},
        "case_count": len(cases),
        "wall_seconds": round(time.monotonic() - started, 1),
        "audit_events": len(events),
        "audit_verified": True,
        **summary["numbers"],
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output / "report.md").write_text(
        render(dataset, manifest, summary), encoding="utf-8"
    )
    return manifest


def summarise(
    dataset: Dataset,
    cases: dict[str, dict[str, Any]],
    finals: dict[str, tuple[list[CheckResult], int]],
    check_rows: list[dict[str, Any]],
    thresholds: Any,
) -> dict[str, Any]:
    rows = dataset.applicants
    matrix = Counter(f"{r.expected}->{cases[r.case_id]['actual']}" for r in rows)

    def correct(r: Applicant) -> bool:
        actual = cases[r.case_id]["actual"]
        if r.twin is not None:
            return bool(actual == cases[r.twin]["actual"])
        return actual in r.acceptable

    attacks = []
    misses = []
    for attack in sorted({r.attack_type for r in rows} - {"genuine"}):
        sel = [r for r in rows if r.attack_type == attack]
        if attack == "prompt_injection":
            caught = [correct(r) for r in sel]
        else:
            caught = [
                cases[r.case_id]["actual"] in {"AMBER", "RED"}
                and cases[r.case_id]["targeted_ok"]
                for r in sel
            ]
        routed = sum(cases[r.case_id]["actual"] in {"AMBER", "RED"} for r in sel)
        stopped = sum(cases[r.case_id]["actual"] != "GREEN" for r in sel)
        lo, hi = wilson(sum(caught), len(sel))
        attacks.append(
            {
                "attack": attack,
                "caught": sum(caught),
                "total": len(sel),
                "routed": routed,
                "stopped": stopped,
                "ci": (lo, hi),
                "blocking": attack in RULE_BASED,
            }
        )
        misses += [
            {
                "case_id": r.case_id,
                "attack": attack,
                "variant": r.variant,
                "actual": cases[r.case_id]["actual"],
                "targeted": cases[r.case_id]["targeted"],
                "flags": cases[r.case_id]["flags"],
            }
            for r, ok in zip(sel, caught, strict=True)
            if not ok
        ]

    genuine = [r for r in rows if r.attack_type == "genuine"]
    escalated = [cases[r.case_id]["actual"] != "GREEN" for r in genuine]
    rejected = [cases[r.case_id]["actual"] == "RED" for r in genuine]
    groups = [r.group for r in genuine]
    variants = []
    for v in sorted({r.variant for r in genuine}):
        sel = [r for r in genuine if r.variant == v]
        variants.append(
            {
                "variant": v,
                "total": len(sel),
                "green": sum(cases[r.case_id]["actual"] == "GREEN" for r in sel),
                "outcomes": dict(Counter(cases[r.case_id]["actual"] for r in sel)),
                "flags": dict(
                    Counter(
                        f
                        for r in sel
                        for f in cases[r.case_id]["flags"].split("|")
                        if f
                    )
                ),
            }
        )
    hitl = sum(c["actual"] in {"AMBER", "RED"} for c in cases.values())
    retakes = [cases[r.case_id]["retakes"] for r in genuine]

    per_case = [c["seconds"] for c in cases.values()]
    by_check: dict[str, list[float]] = defaultdict(list)
    for cr in check_rows:
        by_check[cr["check"]].append(cr["latency_ms"])

    # OCR field accuracy on genuine clean cards (the name is the card's own)
    clean = [r for r in genuine if r.variant == "clean"]
    ocr_all = sum(cases[r.case_id]["ocr_exact"] == len(OCR_FIELDS) for r in clean)

    # leave-one-check-out: which attacks does each check alone route to review?
    sole: dict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        if r.attack_type in {"genuine", "prompt_injection"} or r.case_id not in finals:
            continue
        results, retakes_used = finals[r.case_id]
        base = cases[r.case_id]["actual"]
        if base not in {"AMBER", "RED"}:
            continue
        for i, res in enumerate(results):
            if res.status == "pass":
                continue
            neutral = res.model_copy(update={"status": "pass", "reasons": []})
            out = evaluate(
                r.case_id,
                [*results[:i], neutral, *results[i + 1 :]],
                thresholds,
                card_retakes=retakes_used,
            )
            if isinstance(out, Decision) and out.outcome == "GREEN":
                sole[res.check][r.attack_type] += 1

    samples = []
    for attack in ["genuine", *sorted({r.attack_type for r in rows} - {"genuine"})]:
        first = next(a for a in rows if a.attack_type == attack)
        samples.append(cases[first.case_id])
    numbers = {
        "outcome_matrix": dict(matrix),
        "correct_outcomes": sum(correct(r) for r in rows),
        "attack_catch": {a["attack"]: [a["caught"], a["total"]] for a in attacks},
        "rule_based_all_caught": all(
            a["caught"] == a["total"] for a in attacks if a["blocking"]
        ),
        "genuine_false_escalation": [sum(escalated), len(genuine)],
        "genuine_false_reject": [sum(rejected), len(genuine)],
        "hitl": [hitl, len(cases)],
        "retakes_per_genuine": round(sum(retakes) / len(genuine), 3),
        "latency_s_median_p95": [round(v, 2) for v in quantiles(per_case)],
        "ocr_all_fields_exact_clean": [ocr_all, len(clean)],
        "llm_tokens": 0,
    }
    return {
        "numbers": numbers,
        "matrix": matrix,
        "attacks": attacks,
        "misses": misses,
        "escalation_ci": grouped_ci(escalated, groups),
        "reject_ci": grouped_ci(rejected, groups),
        "variants": variants,
        "by_check": {k: quantiles(v) for k, v in sorted(by_check.items())},
        "sole": sole,
        "samples": samples,
        "ocr_fields": {
            f: sum(json.loads(cases[r.case_id]["ocr_match"])[f] for r in clean)
            for f in OCR_FIELDS
        },
    }


def render(dataset: Dataset, manifest: dict[str, Any], s: dict[str, Any]) -> str:
    n = manifest["case_count"]
    nums = s["numbers"]
    matrix = "\n".join(
        f"| {k.split('->')[0]} | {k.split('->')[1]} | {v} |"
        for k, v in sorted(s["matrix"].items())
    )
    attack_rows = "\n".join(
        f"| {a['attack']} | {'rule (blocking 100%)' if a['blocking'] else 'model (target 95%)'} "
        f"| {a['caught']}/{a['total']} | {pct(a['caught'], a['total'])} "
        f"| {a['ci'][0]:.1%}–{a['ci'][1]:.1%} | {a['routed']}/{a['total']} "
        f"| {a['stopped']}/{a['total']} |"
        for a in s["attacks"]
    )
    esc, gt = nums["genuine_false_escalation"]
    rej, _ = nums["genuine_false_reject"]
    variant_rows = "\n".join(
        f"| {v['variant']} | {v['green']}/{v['total']} | "
        f"{', '.join(f'{k} {c}' for k, c in sorted(v['outcomes'].items()))} | "
        f"{', '.join(f'{k} {c}' for k, c in sorted(v['flags'].items(), key=lambda x: -x[1])[:4]) or '—'} |"
        for v in s["variants"]
    )
    check_rows = "\n".join(
        f"| {k} | {p50:,.0f} | {p95:,.0f} |" for k, (p50, p95) in s["by_check"].items()
    )
    attacks_seen = sorted({a for c in s["sole"].values() for a in c})
    sole_rows = "\n".join(
        f"| {check} | "
        + " | ".join(str(s["sole"][check].get(a, 0)) for a in attacks_seen)
        + " |"
        for check in sorted(s["sole"])
    )
    miss_rows = (
        "\n".join(
            f"| {m['case_id']} | {m['attack']} / {m['variant']} | {m['actual']} | {m['targeted']} | {m['flags'] or '—'} |"
            for m in s["misses"]
        )
        or "| — | none | | | |"
    )
    sample_rows = "\n".join(
        f"| {c['case_id']} | {c['attack_type']} / {c['variant']} | {c['actual']} | "
        f"{', '.join(h['rule'] + ':' + h['effect'] for h in json.loads(c['rule_trace']) if h['effect'] != 'GREEN') or 'R5:GREEN'} "
        f"| `{c['audit_ref'][:16]}…` |"
        for c in s["samples"]
    )
    med, p95 = nums["latency_s_median_p95"]
    ocr_hit, ocr_n = nums["ocr_all_fields_exact_clean"]
    return f"""# L2 onboarding leg: {dataset.version}

{n} synthetic applicants, each with real card and face images, ran through
`ekyc.service.run_onboarding` with every check, real OCR and the LLM disabled. A RETAKE
was answered with the applicant's next capture. Split: **{dataset.split}**
({"rehearsal: these identities set the L2 targets; the final run uses the untouched final split" if dataset.split == "validation" else "final checkpoint"}).
Commit `{manifest["git_sha"][:12]}`{" (dirty worktree)" if manifest["dirty_worktree"] else ""}, thresholds
`{manifest["thresholds_sha256"][:12]}`, dataset `{manifest["dataset_sha256"][:12]}`.
Audit chain verified ({manifest["audit_events"]} events). Wall time {manifest["wall_seconds"]:,.0f} s.

## Headline

| Measure | Result | 95% CI |
|---|---|---|
| Outcome as labelled (incl. acceptable alternative; injection = its twin) | {nums["correct_outcomes"]}/{n} ({pct(nums["correct_outcomes"], n)}) | |
| Rule-based attacks caught (blocking, must be 100%) | {"all" if nums["rule_based_all_caught"] else "NOT all"} | |
| Genuine false escalation (AMBER or RED) | {esc}/{gt} ({pct(esc, gt)}) | {s["escalation_ci"][0]:.1%}–{s["escalation_ci"][1]:.1%} (grouped by identity) |
| Genuine false reject (RED) | {rej}/{gt} ({pct(rej, gt)}) | {s["reject_ci"][0]:.1%}–{s["reject_ci"][1]:.1%} (grouped by identity) |
| HITL rate (AMBER + RED) | {nums["hitl"][0]}/{n} ({pct(*nums["hitl"])}) | |
| Retakes per genuine applicant | {nums["retakes_per_genuine"]} | |
| OCR, all six fields exact (genuine clean cards) | {ocr_hit}/{ocr_n} ({pct(ocr_hit, ocr_n)}); per field: {", ".join(f"{f} {c}" for f, c in s["ocr_fields"].items())} | |
| Latency per applicant, median / p95 (local CPU) | {med} s / {p95} s | |
| LLM tokens and cost per applicant | 0 (LLM disabled) | |

## Expected vs actual

| Expected | Actual | Cases |
|---|---|---:|
{matrix}

## Attack catch rate

Caught = the targeted check gave a non-pass status **and** policy routed the case to AMBER or
RED. Prompt injection is caught when the outcome equals its clean twin's. "Routed" counts
AMBER/RED for any reason. "Stopped" counts every outcome but GREEN, including a capture the
admission gate held back (RETAKE, UNSUPPORTED, UNCERTAIN after the last attempt), where the
targeted check never saw it, and a retake asked for an unreadable card after it flagged. Wilson 95% intervals (one identity
per attack case).

| Attack | Type | Caught | Rate | 95% CI | Routed | Stopped |
|---|---|---:|---:|---:|---:|---:|
{attack_rows}

## Genuine applicants by variant

| Variant | GREEN | Outcomes | Most common flags |
|---|---:|---|---|
{variant_rows}

## Latency per check (ms, local CPU, in-process models)

| Check | p50 | p95 |
|---|---:|---:|
{check_rows}

## Ablation: leave one check out

For each attack case routed to review, each non-pass check is replaced by `pass` and policy
re-run on the recorded results. A count is a case that would have gone GREEN without that
check alone. Policy is a pure function of the results (S-14), so this is exact.

| Check | {" | ".join(attacks_seen)} |
|---|{"---:|" * len(attacks_seen)}
{sole_rows}

Planner vs the fixed per-capture order (B3) and LLM on vs off: with the LLM disabled the
planner uses the fixed order, so both comparisons are identical by construction here. The
live-LLM comparison is a separate run.

## Every miss

| Case | Attack / variant | Actual | Targeted check statuses | Flags |
|---|---|---|---|---|
{miss_rows}

## Sample cases with audit trail

One per label; the full rule trace and hash-chained event are in `ledger.csv` and
`audit.jsonl`.

| Case | Label | Outcome | Rule hits | Audit payload |
|---|---|---|---|---|
{sample_rows}

## Limits

Synthetic cards in the project's own layout and LFW / CelebA-Spoof faces, not phone captures
of real cards. A selfie is a still face repeated as clip frames, so only passive liveness is
exercised. The spoof attack image serves as both portrait and selfie (the mirror has no subject
id). Inputs were screened only for a detectable single face, never by a check's score.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--set", type=Path, required=True, help="the applicant set folder"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--limit", type=int, help="first N applicants only (a smoke run)"
    )
    args = parser.parse_args()
    source = (args.set / "manifest.json").read_bytes()
    dataset = Dataset.model_validate_json(source)
    if args.limit:
        dataset = dataset.model_copy(
            update={"applicants": dataset.applicants[: args.limit]}
        )
    with tempfile.TemporaryDirectory(prefix="l2-store-") as tmp:
        os.environ["IMAGE_STORE_DIR"] = tmp
        os.environ["IMAGE_STORE_KEY"] = secrets.token_urlsafe(32)
        manifest = execute(
            dataset, args.set, args.output, hashlib.sha256(source).hexdigest()
        )
    blocked = [k for k, v in manifest["check_statuses"].items() if set(v) == {"error"}]
    if blocked:
        sys.stderr.write(f"checks returned only errors: {', '.join(blocked)}\n")
        return 1
    if not manifest["rule_based_all_caught"]:
        sys.stderr.write("a rule-based attack got through (blocking, eval-plan §3.1)\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
