"""L1 for #5 face match and #9 duplicate face: choose the two cut points, report once.

    uv run --directory backend python ../eval/l1/face_match.py \
        [--faces ../data/raw/lfw] [--split ../data/manifests/lfw-identity-split-v1.json]

Any face set laid out `<identity>/<image>.jpg` with a split manifest of `tuning` /
`validation` identities: LFW (`data/download/lfw.py`) and the Vietnamese set
(`data/download/face_celeb_vi.py`, LFW is mostly not Asian).

Every face is embedded once with the checks' own engine (`InsightFace`, buffalo_l) and cached
in `data/generated/` (git-ignored); a rerun reuses the cache. The labelled person is the face
nearest the centre (LFW's convention); an image with no face is left out and counted.
`--fixes` applies a set's label corrections (`data/manifests/lfw-label-fixes-v1.json`: one
person under two names merged, mislabelled images dropped). `impostor_over_0.6` counts different-label pairs that score like the same person: in a
scraped set, mostly mislabelled photos, which inflate the false-match rate.

Thresholds are chosen on the `tuning` identities (the validation role of eval-plan §1.1) and
reported on the `validation` identities (its test role); the split is identity-disjoint
(D-029) and nothing is chosen on validation. The label fixes and the consistency rule clean
the tuning identities the cut points are chosen on; validation is reported raw (the
headline) and cleaned (the same steps), so the cleaning cannot flatter the result.
Targets (decided 2026-11-21):

- #5 (higher is safer). Threshold = the lowest score where at most `FAR` of impostor pairs
  pass: the most genuine applicants straight through without breaking the security limit.
  Grey band bottom = the lower of: the score at most `FAIL_GENUINE` of genuine pairs fall
  below, and the score `GREY_FAR` of impostors reach. A genuine near miss is reviewed, not
  failed; the second keeps a band where the set's genuine pairs leave none (LFW compares two
  photos; our applicants a small printed portrait with a selfie, which scores lower).
- #9 (higher is riskier). One face per identity is enrolled (a gallery the size of the
  split); a probe is a new applicant (no other image of them enrolled) or a duplicate (another
  image of them enrolled). Fail line = the lowest score that flags at most `DUP_FALSE_FLAG` of
  new applicants (a false duplicate is RED); grey band bottom = at most `DUP_GREY_FLAG`.
  A larger gallery raises the false-flag rate: the gallery size is reported with it.

Prints counts and rates only (no names, no images) and writes `eval/reports/l1-face_match/
<split version>-<run>/summary.json` with the manifest. Pairs are seeded.
"""

import argparse
import hashlib
import itertools
import json
import subprocess
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import numpy.typing as npt
from PIL import Image

from ekyc.checks.person.faces import Face, InsightFace, cosine
from ekyc.eval.metrics import (
    Metric,
    OperatingPoint,
    at_threshold,
    bootstrap_ci,
    false_alarm_rate_at_recall,
    recall_at_false_alarm_rate,
)
from ekyc.timing import Timer

ROOT = Path(__file__).resolve().parents[2]
SEED = 20261121
FAR = 0.001  # #5: impostor pairs passing
FAIL_GENUINE = 0.005  # #5: genuine pairs below the grey band (failed)
# #5: the grey band reaches down to where this share of impostors would pass
GREY_FAR = 0.01
# A photo whose median cosine to its label's other photos is under this shows someone else.
# Different people reach 0.2 in about 1 pair in 100 (Vietnamese) to 1,000 (LFW); the same
# person's median is about 0.5-0.7.
MIN_CONSISTENCY = 0.2
DUP_FALSE_FLAG = 0.001  # #9: new applicants at or above the fail line
DUP_GREY_FLAG = 0.01  # #9: new applicants at or above the grey band bottom
GENUINE_PER_ID = 20  # cap, so a few heavily photographed people do not dominate
IMPOSTORS = {"tuning": 200_000, "validation": 100_000}


def consistency(ids: list[str], emb: np.ndarray) -> np.ndarray:
    """Per image: the median cosine to the other photos of its label (1.0 when it is alone).

    A photo far from all the others of its label shows another person (a scraped set's wrong
    name, or the wrong face of a group photo) and would count as a failed genuine pair."""
    out = np.ones(len(ids))
    by_id: dict[str, list[int]] = defaultdict(list)
    for i, p in enumerate(ids):
        by_id[p].append(i)
    for members in by_id.values():
        if len(members) < 2:
            continue
        sims = emb[members] @ emb[members].T
        np.fill_diagonal(sims, np.nan)
        out[members] = np.nanmedian(sims, axis=1)
    return out


def central_face(faces: list[Face], w: int, h: int) -> Face | None:
    if not faces:
        return None
    return min(
        faces,
        key=lambda f: (f.box[0] + f.box[2] - w) ** 2 + (f.box[1] + f.box[3] - h) ** 2,
    )


def embed_all(
    lfw: Path, identities: dict[str, str], cache: Path, engine: InsightFace
) -> tuple[list[str], list[str], np.ndarray, int]:
    """(identity per image, image name, embeddings, images with no face) for the split groups."""
    if cache.is_file():
        z = np.load(cache, allow_pickle=False)
        return list(z["ids"]), list(z["names"]), z["emb"], int(z["no_face"])
    ids, names, embs, no_face = [], [], [], 0
    paths = sorted(p for name in identities for p in (lfw / name).glob("*.jpg"))
    start = time.monotonic()
    for k, path in enumerate(paths, 1):
        img = Image.open(path).convert("RGB")
        t = Timer()
        face = central_face(engine.detect(img, t), img.width, img.height)
        if face is None:
            no_face += 1
        else:
            ids.append(path.parent.name)
            names.append(path.name)
            embs.append(engine.embed(img, face, t).astype(np.float32))
        if k % 500 == 0:
            rate = k / (time.monotonic() - start)
            print(f"  embedded {k}/{len(paths)} ({rate:.1f}/s)", file=sys.stderr)
    emb = np.stack(embs)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez(cache, ids=np.array(ids), names=np.array(names), emb=emb, no_face=no_face)
    return ids, names, emb, no_face


def face_pairs(
    rows: list[int],
    ids: list[str],
    emb: np.ndarray,
    impostors: int,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(y: 1 = impostor pair, score = cosine clamped at 0 as #5 does, bootstrap group).

    Genuine pairs of one person are not independent, so they share a group (the identity);
    impostor pairs are drawn independently and each is its own group."""
    by_id: dict[str, list[int]] = defaultdict(list)
    for r in rows:
        by_id[ids[r]].append(r)
    gen: list[tuple[int, int]] = []
    for members in by_id.values():
        pairs = list(itertools.combinations(members, 2))
        if len(pairs) > GENUINE_PER_ID:
            pick = rng.choice(len(pairs), GENUINE_PER_ID, replace=False)
            pairs = [pairs[i] for i in sorted(pick)]
        gen += pairs
    arr = np.array(rows)
    imp: list[tuple[int, int]] = []
    while len(imp) < impostors:
        a, b = rng.choice(arr, 2, replace=False)
        if ids[a] != ids[b]:
            imp.append((int(a), int(b)))
    pairs_all = gen + imp
    y = np.array([0] * len(gen) + [1] * len(imp))
    score = np.array([max(0.0, cosine(emb[a], emb[b])) for a, b in pairs_all])
    group = np.array(
        [f"g:{ids[a]}" for a, _ in gen] + [f"i:{k}" for k in range(len(imp))]
    )
    return y, score, group


def duplicate_probes(
    rows: list[int], ids: list[str], emb: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """(y: 1 = duplicate, score = nearest enrolled cosine clamped at 0, group, gallery size)."""
    by_id: dict[str, list[int]] = defaultdict(list)
    for r in rows:
        by_id[ids[r]].append(r)
    people = sorted(by_id)
    gallery = np.stack([emb[by_id[p][0]] for p in people])  # the first image enrolled
    owner = np.array(people)
    y, score, group = [], [], []
    for p in people:
        members = by_id[p]
        if len(members) >= 2:  # another image of p: a duplicate, p's face is enrolled
            sims = gallery @ emb[members[1]]
            y.append(1)
            score.append(max(0.0, float(sims.max())))
            group.append(f"dup:{p}")
        # p's own image against everyone else: a new applicant, nobody of p enrolled
        sims = gallery @ emb[members[-1]]
        sims[owner == p] = -1.0
        y.append(0)
        score.append(max(0.0, float(sims.max())))
        group.append(f"new:{p}")
    return np.array(y), np.array(score), np.array(group), len(people)


def _op(p: OperatingPoint) -> dict[str, float | int | None]:
    return {
        "threshold": round(p.threshold, 4),
        "recall": round(p.recall, 5),
        "false_alarm_rate": round(p.false_alarm_rate, 5),
        "positives": p.positives,
        "negatives": p.negatives,
    }


def _share(positives: bool, at_or_above: bool, t: float) -> Metric:
    """The share of one class's rows at or above (else below) `t`, as a bootstrap metric."""

    def metric(y: npt.NDArray[np.bool_], s: npt.NDArray[np.float64]) -> float:
        x = s[y] if positives else s[~y]
        return float(np.mean(x >= t if at_or_above else x < t))

    return metric


def _in_band(x: np.ndarray, band: list[float] | None) -> float:
    return float(np.mean((band[0] <= x) & (x <= band[1]))) if band else 0.0


def _ci(
    metric: Metric, y: np.ndarray, s: np.ndarray, groups: np.ndarray
) -> list[float]:
    c = bootstrap_ci(metric, y, s, seed=SEED, groups=groups)
    return [round(c.lower, 5), round(c.upper, 5)]


def report_face_match(
    rows: list[int],
    ids: list[str],
    emb: np.ndarray,
    t: float,
    grey: list[float] | None,
    rng: np.random.Generator,
) -> dict[str, object]:
    y, s, g = face_pairs(rows, ids, emb, IMPOSTORS["validation"], rng)
    rep = at_threshold(y, s, t, "higher_is_safer")
    genuine, impostor = s[y == 0], s[y == 1]
    return {
        "far": round(1 - rep.recall, 5),
        "far_ci95": _ci(_share(True, True, t), y, s, g),
        "frr": round(rep.false_alarm_rate, 5),
        "frr_ci95": _ci(_share(False, False, t), y, s, g),
        "genuine_in_grey": round(_in_band(genuine, grey), 5),
        "genuine_failed": round(float(np.mean(genuine < (grey[0] if grey else t))), 5),
        "impostor_in_grey": round(_in_band(impostor, grey), 5),
        "genuine_pairs": int((y == 0).sum()),
        "impostor_pairs": int((y == 1).sum()),
        "impostor_over_0.6": int((impostor >= 0.6).sum()),
    }


def report_duplicate(
    rows: list[int], ids: list[str], emb: np.ndarray, t: float, grey: list[float] | None
) -> dict[str, object]:
    y, s, g, n = duplicate_probes(rows, ids, emb)
    rep = at_threshold(y, s, t, "higher_is_riskier")
    new, dup = s[y == 0], s[y == 1]
    lo = grey[0] if grey else t
    return {
        "gallery": n,
        "duplicates_to_red": round(rep.recall, 5),
        "duplicates_to_red_ci95": _ci(_share(True, True, t), y, s, g),
        "duplicates_reviewed_or_red": round(float(np.mean(dup >= lo)), 5),
        "new_applicants_failed": round(rep.false_alarm_rate, 5),
        "new_applicants_failed_ci95": _ci(_share(False, True, t), y, s, g),
        "new_applicants_in_grey": round(float(np.mean((new >= lo) & (new < t))), 5),
        "duplicates": int((y == 1).sum()),
        "new_applicants": int((y == 0).sum()),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--faces", type=Path, default=ROOT / "data" / "raw" / "lfw")
    ap.add_argument(
        "--split",
        type=Path,
        default=ROOT / "data" / "manifests" / "lfw-identity-split-v1.json",
    )
    ap.add_argument(
        "--fixes",
        type=Path,
        help="label fixes for the set (merge names of one person, drop mislabelled images)",
    )
    ap.add_argument(
        "--min-consistency",
        type=float,
        default=MIN_CONSISTENCY,
        help="drop an image whose median cosine to its label's other photos is below this",
    )
    args = ap.parse_args()
    split = json.loads(args.split.read_text(encoding="utf-8"))
    groups = {
        k: v for k, v in split["identities"].items() if v in ("tuning", "validation")
    }
    engine = InsightFace(input_size=320)  # #9's engine; the face fills an LFW image
    split_sha = hashlib.sha256(args.split.read_bytes()).hexdigest()
    model = engine.version.replace("/", "-")
    cache = ROOT / "data" / "generated" / f"emb-{model}-{split_sha[:12]}.npz"
    raw_ids, names, raw_emb, no_face = embed_all(args.faces, groups, cache, engine)
    fixes = json.loads(args.fixes.read_text(encoding="utf-8")) if args.fixes else {}
    keep = [i for i, n in enumerate(names) if n not in fixes.get("drop", {})]
    merge = fixes.get("merge", {})
    fixed_ids = [merge.get(raw_ids[i], raw_ids[i]) for i in keep]
    fixed_emb = raw_emb[keep]
    consistent = consistency(fixed_ids, fixed_emb) >= args.min_consistency
    ids = [p for p, ok in zip(fixed_ids, consistent, strict=True) if ok]
    emb = fixed_emb[consistent]

    def split_rows(of: list[str], group: str) -> list[int]:
        return [i for i, p in enumerate(of) if groups[p] == group]

    rng = np.random.default_rng(SEED)
    out: dict[str, object] = {
        "images_with_face": len(raw_ids),
        "images_without_face": no_face,
        "images_dropped_by_fixes": len(names) - len(keep),
        "images_dropped_inconsistent": len(fixed_ids) - len(ids),
    }

    # Cut points are chosen on the cleaned tuning identities only. Validation is reported raw
    # (no fix, no consistency rule: the headline) and cleaned (the same steps as tuning).
    tuning = split_rows(ids, "tuning")
    y, s, _ = face_pairs(tuning, ids, emb, IMPOSTORS["tuning"], rng)
    t5 = false_alarm_rate_at_recall(y, s, 1 - FAR, "higher_is_safer")
    by_genuine = recall_at_false_alarm_rate(y, s, FAIL_GENUINE, "higher_is_safer")
    by_impostor = false_alarm_rate_at_recall(y, s, 1 - GREY_FAR, "higher_is_safer")
    low = min(by_genuine, by_impostor, key=lambda p: p.threshold)
    grey5 = (
        [round(low.threshold, 4), round(t5.threshold, 4)]
        if low.threshold < t5.threshold
        else None
    )
    yd, sd, _, n_t = duplicate_probes(tuning, ids, emb)
    t9 = recall_at_false_alarm_rate(yd, sd, DUP_FALSE_FLAG, "higher_is_riskier")
    g9 = recall_at_false_alarm_rate(yd, sd, DUP_GREY_FLAG, "higher_is_riskier")
    grey9 = (
        [round(g9.threshold, 4), round(t9.threshold, 4)]
        if g9.threshold < t9.threshold
        else None
    )
    out["face_match"] = {
        "chosen_on_tuning": {
            "threshold": _op(t5),
            "grey_bottom": _op(low),
            "grey_zone": grey5,
        },
        "validation_raw": report_face_match(
            split_rows(raw_ids, "validation"),
            raw_ids,
            raw_emb,
            t5.threshold,
            grey5,
            rng,
        ),
        "validation_cleaned": report_face_match(
            split_rows(ids, "validation"), ids, emb, t5.threshold, grey5, rng
        ),
    }
    out["duplicate_face"] = {
        "chosen_on_tuning": {
            "fail": _op(t9),
            "grey_bottom": _op(g9),
            "grey_zone": grey9,
            "gallery": n_t,
        },  # fmt: skip
        "validation_raw": report_duplicate(
            split_rows(raw_ids, "validation"), raw_ids, raw_emb, t9.threshold, grey9
        ),
        "validation_cleaned": report_duplicate(
            split_rows(ids, "validation"), ids, emb, t9.threshold, grey9
        ),
    }

    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                         cwd=ROOT).stdout.strip()  # fmt: skip
    out["manifest"] = {
        "run": datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"),
        "git": sha,
        "model": engine.version,
        "split": split["version"],
        "split_sha256": split_sha,
        "fixes": fixes.get("version"),
        "fixes_sha256": (
            hashlib.sha256(args.fixes.read_bytes()).hexdigest() if args.fixes else None
        ),
        "seed": SEED,
        "targets": {
            "far": FAR,
            "fail_genuine": FAIL_GENUINE,
            "grey_far": GREY_FAR,
            "min_consistency": args.min_consistency,
            "dup_false_flag": DUP_FALSE_FLAG,
            "dup_grey_flag": DUP_GREY_FLAG,
        },  # fmt: skip
    }
    run = f"{split['version']}-{out['manifest']['run']}"  # type: ignore[index]
    dest = ROOT / "eval" / "reports" / "l1-face_match" / run
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "summary.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    print(f"wrote {dest / 'summary.json'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
