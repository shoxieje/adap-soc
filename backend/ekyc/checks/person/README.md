# checks/person: group B

**Owner:** M1.

All four read the liveness capture (`CheckInput.refs["liveness_capture"]`, D-035); #5 also reads
the card front (`refs["card_front"]`). Models are pinned by SHA-256 (D-038) and fetched with
`uv run --directory backend python ../data/download/face_models.py`; a missing or mismatched
file is `error` (MODEL_MISSING, MODEL_HASH_MISMATCH or MODEL_UNREADABLE), never a pass. Until a threshold is tuned the check reports
its score with `error` / THRESHOLD_NOT_SET.

| File | What |
|---|---|
| `faces.py` | `FaceEngine` and `InsightFace`: SCRFD faces + five landmarks, ArcFace embedding on the aligned face, `head_pose` from the landmarks |
| `spoof.py` | `SpoofModel`, `Live1` (served: LIVE-1 r02, 224 px RGB) and `MiniFASNet` (the L1 baseline, 80 px BGR): p(live) on a 2.7x face crop |
| `face_match.py` | **#5**: ArcFace cosine, card portrait vs the still. More than one face on the card photo is `error` (MULTIPLE_FACES_ON_CARD): the applicant's own face behind the card would match |
| `liveness.py` | **#6**: reads every frame; fails on a challenge not performed, in the wrong order or with a pose jump (`challenge.py`), a face lost or a second face, or another identity than the still; otherwise the 25 % quantile of p(live) on the near-frontal frames and the still meets the threshold. Names up to 4 audit frames |
| `challenge.py` | Pose labels relative to the applicant's own straight pose (the still), held actions, the reasons. Pure functions; the bounds are first settings, set on team recordings (D-036) |
| `deepfake.py` | **#7**, report-only (R2b): median p(generated) of CommunityForensics ViT-S over the still and 8 frames |
| `duplicate.py` | **#9**: nearest face of another case under another ID number, through the `FaceIndex` the service opens with `face_index_scope` (`app/face_index.py`, the `faceembedding` table); then enrols this face. No index is `error` |

**Contract:** one `CheckResult` per check; embeddings live in `faceembedding`, never in
evidence. Tuning identities never appear in the L2 applicant set (eval-plan §1.1). Tests:
`tests/unit/test_person_checks.py` (fake models, real store); `tests/integration/crud/test_check_runs.py` (`SqlFaceIndex`).
