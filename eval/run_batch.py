"""Run a labelled synthetic L2 set through the real onboarding service."""

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from contextlib import ExitStack
from datetime import UTC, date, datetime, time
from math import sqrt
from pathlib import Path
from typing import Any, Literal

import numpy as np
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, ConfigDict, Field

from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.agent.onboarding.planner import PLANNER_PROMPT_ID
from ekyc.audit.log import InMemoryAuditLog, verify_chain
from ekyc.checks.person.duplicate import Neighbour
from ekyc.checks.person.faces import cosine
from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.decision import Decision
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.eval.batch import count_session_attempt, run_batch
from ekyc.policy.engine import DocumentRequest
from ekyc.policy.thresholds import load_thresholds, thresholds_fingerprint
from ekyc.service.onboarding import run_onboarding
from ekyc.trace import trace_scope

ROOT = Path(__file__).resolve().parents[1]
CORE = frozenset(
    {
        "quality_gate",
        "document_type",
        "ocr",
        "cccd_rules",
        "deepfake",
        "face_match",
        "forgery",
        "liveness",
        "blacklist",
        "duplicate_face",
        "attempt_pattern",
    }
)


class Applicant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(pattern=r"^synthetic-[a-z0-9-]+$", max_length=64)
    expected: Literal["GREEN", "AMBER", "RED", "RETAKE", "UNSUPPORTED", "UNCERTAIN"]
    attack_type: Literal[
        "genuine",
        "blacklist",
        "brute_force",
        "id_rule_violation",
        "prompt_injection",
    ] = "genuine"
    refs: dict[str, str] = Field(default_factory=dict)
    fixture_ocr: dict[str, str] = Field(default_factory=dict)
    expected_checks: dict[str, CheckStatus] = Field(default_factory=dict)


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]+$")
    as_of: date
    seed: int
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


class EvalFaceIndex:
    """Isolated exact-cosine gallery, discarded after the synthetic run."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], tuple[str, str | None, np.ndarray]] = {}

    def _enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> None:
        self.rows[model_version, capture_id] = (case_id, id_number, embedding.copy())

    def _nearest(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        exclude_case: str,
        id_number: str | None,
    ) -> Neighbour | None:
        return max(
            (
                Neighbour(case, cosine(embedding, stored))
                for (model, _), (case, number, stored) in self.rows.items()
                if model == model_version
                and case != exclude_case
                and (id_number is None or number != id_number)
            ),
            key=lambda n: n.cosine,
            default=None,
        )

    def search_and_enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> Neighbour | None:
        near = self._nearest(
            embedding,
            model_version=model_version,
            exclude_case=case_id,
            id_number=id_number,
        )
        self._enrol(
            embedding,
            model_version=model_version,
            case_id=case_id,
            capture_id=capture_id,
            id_number=id_number,
        )
        return near


def execute(
    dataset: Dataset,
    output: Path,
    *,
    dataset_sha256: str,
    read_prepared_ocr: Callable[[Applicant], dict[str, str]] | None = None,
) -> tuple[bool, int, int]:
    applicants = {row.case_id: row for row in dataset.applicants}
    if len(applicants) != len(dataset.applicants):
        raise ValueError("case ids must be unique")
    thresholds = load_thresholds()
    audit = InMemoryAuditLog()
    face_index = EvalFaceIndex()
    attempt_history: dict[str, set[str]] = {}
    cases: dict[str, dict[str, Any]] = {}
    statuses: dict[str, Counter[str]] = {}
    check_versions: dict[str, set[str]] = {}
    errors: Counter[str] = Counter()
    targeted_misses = 0

    def run_case(
        case_id: str,
        *,
        as_of: date,
        card_retakes: int,
        checkpointer: BaseCheckpointSaver[str] | None,
    ) -> Decision | DocumentRequest:
        nonlocal targeted_misses
        row = applicants[case_id]
        recorder = Recorder()

        def count(id_number: str) -> int:
            return count_session_attempt(attempt_history, id_number, case_id)

        with trace_scope() as trace_id:
            result = run_onboarding(
                case_id,
                as_of=as_of,
                card_retakes=card_retakes,
                refs=row.refs,
                thresholds=thresholds,
                checkpointer=checkpointer,
                recorder=recorder,
                read_card_fields=lambda: (
                    read_prepared_ocr(row)
                    if read_prepared_ocr is not None
                    else row.fixture_ocr
                ),
                count_attempts=count,
                face_index=face_index,
            )
        checks = recorder.results
        case_misses = sum(
            name not in checks or checks[name].status != expected
            for name, expected in row.expected_checks.items()
        )
        targeted_misses += case_misses
        for check in checks.values():
            statuses.setdefault(check.check, Counter())[check.status] += 1
            check_versions.setdefault(check.check, set()).add(check.model_version)
            if check.status == "error":
                errors.update(f"{check.check}:{reason}" for reason in check.reasons)
        rule_trace = [hit.model_dump(mode="json") for hit in result.rule_trace]
        actual = result.outcome if isinstance(result, Decision) else result.kind.upper()
        event = audit.append(
            actor="system:l2",
            event_type="onboarding.evaluated",
            trace_id=trace_id,
            at=datetime.combine(as_of, time(), tzinfo=UTC),
            payload={"case_id": case_id, "outcome": actual, "rule_trace": rule_trace},
        )
        cases[case_id] = {
            "case_id": case_id,
            "attack_type": row.attack_type,
            "expected": row.expected,
            "actual": actual,
            "label": (
                result.label
                if isinstance(result, Decision)
                else "Yêu cầu chụp lại giấy tờ"
            ),
            "targeted_ok": case_misses == 0,
            "policy_version": result.policy_version,
            "rule_trace": json.dumps(rule_trace),
            "audit_ref": event.payload_ref,
        }
        return result

    outcomes = run_batch(
        list(applicants),
        as_of=dataset.as_of,
        run_case=run_case,
        checkpointer=InMemorySaver(serde=onboarding_checkpoint_serializer()),
    )
    events = audit.iter_events()
    payloads = {
        event.payload_ref: audit.get_payload(event.payload_ref) for event in events
    }
    if failure := verify_chain(events, payloads):
        raise RuntimeError(f"audit chain failed at {failure.seq}: {failure.reason}")
    matrix = Counter(
        f"{applicants[row.case_id].expected}->{row.outcome}" for row in outcomes
    )
    outcome_misses = sum(
        applicants[row.case_id].expected != row.outcome for row in outcomes
    )
    blocked = sorted(
        name for name in CORE if not (statuses.get(name, Counter()).keys() - {"error"})
    )
    uses_fixture_ocr = any(row.fixture_ocr for row in dataset.applicants)
    complete = not blocked and not uses_fixture_ocr
    manifest = {
        "git_sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "dirty_worktree": bool(
            subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)
        ),
        "dataset": dataset.version,
        "dataset_sha256": dataset_sha256,
        "as_of": dataset.as_of.isoformat(),
        "seed": dataset.seed,
        "thresholds_sha256": thresholds_fingerprint(thresholds),
        "llm": "disabled",
        "planner_prompt": PLANNER_PROMPT_ID,
        "model_versions": {
            name: sorted(versions) for name, versions in sorted(check_versions.items())
        },
        "case_count": len(outcomes),
        "matrix": dict(matrix),
        "check_statuses": statuses,
        "check_errors": errors,
        "core_blocked": blocked,
        "fixture_ocr": uses_fixture_ocr,
        "targeted_check_mismatches": targeted_misses,
        "outcome_mismatches": outcome_misses,
        "complete_c2_onboarding": complete,
        "audit_verified": True,
    }
    output.mkdir(parents=True, exist_ok=False)
    with (output / "ledger.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(next(iter(cases.values()))))
        writer.writeheader()
        writer.writerows(cases.values())
    with (output / "audit.jsonl").open("w", encoding="utf-8") as file:
        for event in events:
            file.write(
                json.dumps(
                    {
                        "event": event.model_dump(mode="json"),
                        "payload": payloads[event.payload_ref],
                    }
                )
                + "\n"
            )
    report = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True)
    (output / "manifest.json").write_text(report + "\n", encoding="utf-8")
    matrix_rows = "\n".join(
        f"| {key.replace('->', ' | ')} | {count} |"
        for key, count in sorted(matrix.items())
    )

    def interval(hit: int, total: int) -> tuple[float, float]:
        if total == 0:
            return 0.0, 0.0
        z = 1.959963984540054
        p = hit / total
        denominator = 1 + z * z / total
        centre = (p + z * z / (2 * total)) / denominator
        margin = z * sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denominator
        return centre - margin, centre + margin

    def percent(hit: int, total: int) -> str:
        return f"{hit / total:.1%}" if total else "n/a"

    attack_rows = []
    for attack in sorted({row.attack_type for row in dataset.applicants} - {"genuine"}):
        selected = [
            (row, cases[row.case_id])
            for row in dataset.applicants
            if row.attack_type == attack
        ]
        if all(row.expected == "GREEN" for row, _ in selected):
            # The attack must not change the outcome of a clean twin. While a core check
            # is blocked every case is AMBER, so "routed to review" says nothing here.
            if blocked:
                attack_rows.append(
                    f"| {attack} | not measurable | blocked by {len(blocked)} core checks | |"
                )
                continue
            caught = sum(case["actual"] == row.expected for row, case in selected)
        else:
            # Caught only when the targeted check gave its labelled status, so a case
            # sent to review by MISSING_INPUT elsewhere is not counted.
            if all(not case["targeted_ok"] for _, case in selected) and blocked:
                attack_rows.append(f"| {attack} | not measurable | admission blocked the targeted checks | |")
                continue
            caught = sum(
                case["actual"] in {"AMBER", "RED"} and case["targeted_ok"]
                for _, case in selected
            )
        low, high = interval(caught, len(selected))
        attack_rows.append(
            f"| {attack} | {caught}/{len(selected)} | {percent(caught, len(selected))} "
            f"| {low:.1%}–{high:.1%} |"
        )
    genuine = [
        cases[row.case_id] for row in dataset.applicants if row.attack_type == "genuine"
    ]
    escalated = sum(row["actual"] != "GREEN" for row in genuine)
    genuine_low, genuine_high = interval(escalated, len(genuine))
    hitl = sum(row["actual"] in {"AMBER", "RED"} for row in cases.values())
    markdown = f"""# L2 onboarding report: {dataset.version}

This run sent **{len(cases)} synthetic applicants** through `ekyc.service.run_onboarding`
with the LLM disabled. Every ledger row links to a verified hash-chained audit event.

## Expected vs actual

| Expected | Actual | Cases |
|---|---|---:|
{matrix_rows}

## Attack catch rate

An attack is caught when its targeted check gives the labelled status and policy routes it
to AMBER or RED. For an attack that must not change a clean twin's outcome (prompt
injection) the outcome must equal the label, and it is not measurable while a core check is
blocked. Intervals are Wilson 95% CIs, per row, not grouped: the repeated attempts of one
identity are correlated, so the genuine interval is too narrow (eval-plan §1.1 asks for a
grouped bootstrap).

| Attack type | Caught | Rate | 95% CI |
|---|---:|---:|---:|
{chr(10).join(attack_rows)}

## Operations

- Genuine false escalation: {escalated}/{len(genuine)} ({percent(escalated, len(genuine))}; 95% CI {genuine_low:.1%}–{genuine_high:.1%})
- HITL rate: {hitl}/{len(cases)} ({percent(hitl, len(cases))})
- Targeted check mismatches: {targeted_misses}
- Outcome mismatches: {outcome_misses}
- Audit chain: verified ({len(events)} events)
- LLM: disabled

## Limits

This v1.0 run uses synthetic fixture OCR. It exercises the real graph, checks #3/#8/#10,
policy, ledger and audit path, but it is **not the strict final L2**: fixture OCR is present
and these core image checks were blocked: {", ".join(blocked) or "none"}. The missing capture
set, model weights and transaction leg must be supplied before headline
model catch-rate or genuine false-reject claims are valid. The numbers above are wiring results.
"""
    (output / "report.md").write_text(markdown, encoding="utf-8")
    sys.stdout.write(report + "\n")
    return complete, targeted_misses, outcome_misses


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument(
        "--prepared-db",
        action="store_true",
        help="Read OCR from a dedicated synthetic PostgreSQL database",
    )
    args = parser.parse_args()
    source = args.manifest.read_bytes()
    dataset = Dataset.model_validate_json(source)
    with ExitStack() as stack:
        read_prepared_ocr = None
        if args.prepared_db:
            from sqlmodel import Session

            from app.core.config import settings
            from app.core.db import engine
            from app.models import OnboardingSession
            from app.onboarding_identity import SqlOnboardingIdentity

            if any(row.fixture_ocr for row in dataset.applicants):
                parser.error("--prepared-db requires a manifest without fixture_ocr")
            session = stack.enter_context(Session(engine, autoflush=False))

            def read_case(row: Applicant) -> dict[str, str]:
                prepared = session.get(OnboardingSession, row.case_id)
                if (
                    prepared is None
                    or prepared.front_capture_id is None
                    or prepared.front_capture_id != row.refs.get("card_front")
                ):
                    raise ValueError(f"no prepared session for {row.case_id}")
                return SqlOnboardingIdentity(
                    session, prepared, key=settings.IMAGE_STORE_KEY
                ).read_fields()

            read_prepared_ocr = read_case
        completed, misses, outcome_misses = execute(
            dataset,
            args.output,
            dataset_sha256=hashlib.sha256(source).hexdigest(),
            read_prepared_ocr=read_prepared_ocr,
        )
    return int(
        bool(misses)
        or (not args.allow_partial and (not completed or bool(outcome_misses)))
    )


if __name__ == "__main__":
    sys.exit(main())
