# data

**Owners:** M3 (A, datasets and data doc), M1 (`gen_cccd.py`, `gen_applicants.py`, document
and face sets). Plan: `docs/tech/data.md`.

Holds download scripts, generators and manifests only. **No data in git.**

| Path | What | In git |
|---|---|---|
| `download/` | One script per dataset; prints the licence and where it saved the files | yes |
| `gen_cccd.py` | Synthetic CCCD generator, a library (M1). Our own layout; every card carries a visible "MẪU / SPECIMEN – SYNTHETIC" watermark | yes |
| `gen_applicants.py` | Synthetic L2 applicant set (M2) | yes |
| `make_capture.py` | A `LivenessCapture` folder from a clip or a folder of frames, for #6 before the real upload exists (D-035) | yes |
| `manifests/` | Split definitions and dataset versions (small text files) | yes |
| `raw/` | Downloaded datasets (IBM AML, Elliptic, PaySim, IEEE-CIS, CelebA-Spoof, MIDV-500, SIDTD, LFW...) | **no** (git-ignored) |
| `generated/` | Generated cards, applicants, augmentations | **no** (git-ignored) |
| `weights/` | Model weights and checkpoints | **no** (git-ignored) |

Never commit or redistribute CelebA-Spoof or IEEE-CIS data. No real citizen data, ever. Team
selfies and liveness clips (D-036) need written consent, stay out of git and are deleted at project end.
