# capture: receiving the wizard's uploads

**Owner:** Lead.

The server side of D-033 (card) and D-035 (liveness clip). Media validation rejects malformed uploads with a stable `CaptureRejected.code`. Card routes then call `service.admission.assess_card`: quality and document support/side feedback is returned as `CardAdmission` and persisted inside `once()`. The wizard has distinct retake, unsupported replacement, uncertainty/review and outage paths. Admission is checked again by the onboarding service.

| Module | What |
|---|---|
| `card.py` | `ingest_card`: a JPEG / PNG frame, stored unchanged (re-encoded only to drop EXIF) -> `CardCapture` |
| `liveness.py` | `draw_challenge` (actions from `liveness_clip.challenge_pool`, then `straight`); `ingest_clip`: container, codec, resolution, the cap by demuxing, a bounded decode, frames on a fixed grid without duplicates -> `LivenessCapture` |
| `images.py` | `check_image`: format, size, orientation |

Routes (`app/api/routes/captures.py`, applicants only):

| Route | Does |
|---|---|
| `POST /captures/card/{front,back}` | upload one card side |
| `POST /captures/liveness/sessions` | open a challenge: `{nonce, challenge: [{action, gap_ms}], cap_ms}`; at most `max_sessions_24h` per applicant |
| `POST /captures/liveness/sessions/{nonce}` | upload `clip` + `still`; the nonce is single-use, valid for the cap + `upload_grace_s` |

The bounds live in `thresholds.yaml` (`liveness_clip`); the challenge pool is M1's call (A-010).
Not verified yet: rotation of an iPhone MP4 (display matrix); needs one clip recorded by a team
member on Safari.
