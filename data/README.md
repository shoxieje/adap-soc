# data

**Owners:** M3 (A, datasets and data doc), M1 (`gen_cccd.py`, `gen_applicants.py`, document
and face sets). Plan: `docs/tech/data.md`.

Holds download scripts, generators and manifests only. **No data in git.**

| Path | What | In git |
|---|---|---|
| `download/` | One script per dataset; prints the licence and where it saved the files | yes |
| `gen_cccd.py` | Synthetic CCCD generator, a library (M1). Our own layout; every card carries a visible "MẪU / SPECIMEN – SYNTHETIC" watermark | yes |
| `gen_applicants.py` | Synthetic L2 applicant set (M2) | yes |
| `gen_c2_smoke.py` | Nine deterministic synthetic submissions with fixture OCR for the C2 rule-check smoke (M2) | yes |
| `gen_recapture_kit.py` | The CCCD recapture kit for #4: the card plan, A4 print sheets and screen images, each card with four ArUco markers (`docs/tech/data.md` §5.1) | yes |
| `ingest_recaptures.py` | Indexes the team's recapture photos: card and corners from the markers, coverage against the plan | yes |
| `make_capture.py` | Puts a card image, a liveness clip or a folder of frames into the image store through the same ingest as the upload routes; prints the `CardCapture` / `LivenessCapture` (D-033, D-035) | yes |
| `manifests/` | Split definitions and dataset versions (small text files) | yes |
| `raw/` | Downloaded datasets (IBM AML, Elliptic, PaySim, IEEE-CIS, CelebA-Spoof, MIDV-500, SIDTD, LFW...) | **no** (git-ignored) |
| `generated/` | Generated cards, applicants, augmentations | **no** (git-ignored) |
| `weights/` | Model weights: `<model-id>/<run>/` with the model file and `manifest.json` (D-038); shared outside git, for example as one GitHub release per run on our private repo, tag `weights-<model-id>-<run>` (`gh release download`). Mounted read-only into the backend container; `WEIGHTS_DIR` overrides the path | **no** (git-ignored) |

Never commit or redistribute CelebA-Spoof or IEEE-CIS data. No real citizen data, ever. Team
selfies and liveness clips (D-036) need written consent, stay out of git and are deleted at project end.

DOC-1 training uses `build_document_type.py` (watermarked front/back and non-ID cards with balanced portrait presence, document-disjoint splits, public mock negatives) and `ekyc.checks.document.train_type`. Weights and images stay ignored. See [document admission](../docs/tech/document-admission.md) for commands and limits.

DOC-1 v4 freezes 2,572 training, 656 validation and 800 independent test images. The training archive excludes all test images and labels; the separate sealed test stays out of the Colab runtime. Source attribution, hash audits, commands and measured preparation limits are in [the v4 protocol](../docs/tech/document-type-v4.md).

DOC-1/r03 uses immutable model states, validation evidence, a source snapshot and a hash-bound release freeze. User-authorized Colab backups live under `MyDrive/Agentic_eKYC/DOC-1/r03`; no archive or weight belongs in git. See the [document classifier MLOps runbook](../docs/tech/document-classifier-mlops.md) for verification and recovery limits.
