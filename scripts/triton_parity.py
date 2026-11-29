"""Same outcomes on both inference backends: the demo samples through `run_onboarding`.

`run` sends every synthetic sample in `data/generated/demo-samples/` (`data/build_demo_samples.py`)
through the real onboarding service, on the backend `EKYC_INFERENCE_BACKEND` names, and writes
each case's decision and check results to a JSON file. `compare` sets two such files side by
side: decisions, statuses and reasons must be equal and scores within `--atol`; it also prints
each check's median latency (the first, cold call left out).

    cd backend
    uv run python ../scripts/triton_parity.py run local.json
    EKYC_INFERENCE_BACKEND=triton uv run python ../scripts/triton_parity.py run triton.json
    uv run python ../scripts/triton_parity.py compare local.json triton.json

`--shard i/N` runs only every N-th cohort case, starting at the i-th, and prints the shard's
wall time: N such runs at once, in N worker containers, give the throughput of N workers
(`docker compose up --scale worker-checks=N`) on one backend.
"""

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "generated" / "demo-samples"
AS_OF = date(2026, 11, 25)  # the samples' capture day (build_demo_samples.py)
FPS = 10
# `ok` before `duplicate`, so #9 finds the face it should; the cohort after them.
FIRST = ["ok", "face", "forged", "duplicate"]


class Sink:
    def __init__(self) -> None:
        self.fields: dict[str, dict[str, str]] = {}

    def save(
        self,
        *,
        case_id: str,
        capture_id: str,
        fields: Mapping[str, str],
        confidences: Mapping[str, float],
    ) -> None:
        self.fields[case_id] = dict(fields)


class Index:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str | None, np.ndarray]] = []

    def _enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> None:
        self.rows.append((model_version, case_id, id_number, embedding.copy()))

    def _nearest(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        exclude_case: str,
        id_number: str | None,
    ) -> Any:
        from ekyc.checks.person.duplicate import Neighbour
        from ekyc.checks.person.faces import cosine

        return max(
            (
                Neighbour(case, cosine(embedding, e))
                for model, case, number, e in self.rows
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
    ) -> Any:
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


class Recorder:
    def __init__(self) -> None:
        self.results: dict[str, Any] = {}

    def record(self, inp: Any, cfg: Any, result: Any, *, trace_id: str) -> None:
        self.results[result.check] = result


def folders(shard: tuple[int, int] | None) -> list[tuple[str, Path]]:
    named = [(s, SAMPLES / s) for s in FIRST]
    cohort = [
        (f"cohort/{p.name}", p)
        for p in sorted((SAMPLES / "cohort").iterdir())
        if p.is_dir()
    ]
    if shard is None:
        return [*named, *cohort]
    i, n = shard
    # each shard has its own face index: a person split across shards is no duplicate (#9),
    # so a sharded run measures throughput, not parity
    return cohort[i::n]


def run(out: Path, shard: tuple[int, int] | None) -> None:
    from ekyc.capture.card import ingest_card
    from ekyc.capture.images import check_image
    from ekyc.checks.triton import inference_backend
    from ekyc.contracts.decision import Decision
    from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
    from ekyc.service.onboarding import run_onboarding
    from ekyc.storage.captures import new_capture_id, save_capture
    from ekyc.storage.store import new_ref, open_store

    store = open_store()
    sink, index = Sink(), Index()
    cases: dict[str, Any] = {}
    start = time.perf_counter()
    for sample, folder in folders(shard):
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
        live = LivenessCapture(
            capture_id=new_capture_id(),
            session_nonce=f"parity-{new_capture_id()}",
            challenge=["straight"],
            still=frames[-1].image,
            frames=frames,
            decode_fps=FPS,
            duration_ms=len(frames) * 1000 // FPS,
            width=images[0].width,
            height=images[0].height,
        )
        save_capture(store, live)
        case_id = f"synthetic-parity-{sample.replace('/', '-')}"
        recorder = Recorder()
        result = run_onboarding(
            case_id,
            as_of=AS_OF,
            card_retakes=0,
            refs={
                "card_front": front.capture_id,
                "card_back": back.capture_id,
                "liveness_capture": live.capture_id,
            },
            recorder=recorder,
            face_index=index,
            card_field_sink=sink,
            read_card_fields=lambda c=case_id: sink.fields.get(c, {}),
            count_attempts=lambda _: 0,
        )
        cases[sample] = {
            "outcome": result.outcome if isinstance(result, Decision) else "RETAKE",
            "done_s": round(time.perf_counter() - start, 3),
            "checks": {
                name: {
                    "status": r.status,
                    "score": r.score,
                    "reasons": r.reasons,
                    "model_version": r.model_version,
                    "latency_ms": r.latency_ms,
                }
                for name, r in recorder.results.items()
            },
        }
        print(f"{sample:12} {cases[sample]['outcome']}", file=sys.stderr)
    wall_s = time.perf_counter() - start
    print(f"{len(cases)} cases in {wall_s:.1f} s", file=sys.stderr)
    out.write_text(
        json.dumps(
            {"backend": inference_backend(), "wall_s": wall_s, "cases": cases},
            indent=1,
        )
    )


def compare(a_path: Path, b_path: Path, atol: float) -> int:
    a, b = json.loads(a_path.read_text()), json.loads(b_path.read_text())
    if a["backend"] == b["backend"]:
        sys.exit(f"both runs are on {a['backend']}: compare one run per backend")
    diffs: list[str] = []
    for sample in sorted(a["cases"].keys() ^ b["cases"].keys()):
        diffs.append(f"{sample}: in one run only")
    gaps: dict[str, float] = {}
    latency: dict[str, dict[str, list[int]]] = {}
    for sample in a["cases"].keys() & b["cases"].keys():
        ca, cb = a["cases"][sample], b["cases"][sample]
        if ca["outcome"] != cb["outcome"]:
            diffs.append(f"{sample}: outcome {ca['outcome']} != {cb['outcome']}")
        for name in sorted(ca["checks"].keys() ^ cb["checks"].keys()):
            diffs.append(f"{sample} {name}: ran on one backend only")
        for name in ca["checks"].keys() & cb["checks"].keys():
            ra, rb = ca["checks"][name], cb["checks"][name]
            for key in ("status", "reasons", "model_version"):
                if ra[key] != rb[key]:
                    diffs.append(f"{sample} {name}: {key} {ra[key]} != {rb[key]}")
            if (ra["score"] is None) != (rb["score"] is None):
                diffs.append(f"{sample} {name}: score {ra['score']} != {rb['score']}")
            elif ra["score"] is not None:
                gap = abs(ra["score"] - rb["score"])
                gaps[name] = max(gaps.get(name, 0.0), gap)
                if gap > atol:
                    diffs.append(
                        f"{sample} {name}: score {ra['score']} vs {rb['score']}"
                    )
            for side, r in ((a["backend"], ra), (b["backend"], rb)):
                latency.setdefault(name, {}).setdefault(side, []).append(
                    r["latency_ms"]
                )
    print(f"{len(a['cases'])} cases, {a['backend']} vs {b['backend']}\n")
    print(
        f"{'check':16} {'max |Δscore|':>13} {a['backend'] + ' p50':>12} {b['backend'] + ' p50':>12}"
    )
    for name, sides in latency.items():
        p50 = [
            statistics.median(sides[s][1:] or sides[s])
            for s in (a["backend"], b["backend"])
        ]
        print(
            f"{name:16} {gaps.get(name, 0.0):13.2e} {p50[0]:10.0f}ms {p50[1]:10.0f}ms"
        )
    print()
    print("\n".join(diffs) if diffs else f"no differences (score atol {atol})")
    return 1 if diffs else 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("out", type=Path)
    r.add_argument(
        "--shard", help="i/N, 0 <= i < N: every N-th cohort case from the i-th"
    )
    c = sub.add_parser("compare")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)
    c.add_argument("--atol", type=float, default=1e-4)
    args = p.parse_args()
    if args.cmd == "compare":
        return compare(args.a, args.b, args.atol)
    with tempfile.TemporaryDirectory() as store_dir:  # a throwaway encrypted store
        os.environ["IMAGE_STORE_DIR"] = store_dir
        os.environ.setdefault("IMAGE_STORE_KEY", "parity-run-only")
        shard = None
        if args.shard:
            i, n = (int(v) for v in args.shard.split("/"))
            if not 0 <= i < n:
                p.error("--shard i/N needs 0 <= i < N")
            shard = (i, n)
        run(args.out, shard)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
