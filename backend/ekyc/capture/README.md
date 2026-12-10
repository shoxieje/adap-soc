# capture: receiving the wizard's uploads

**Owner:** Lead.

The server side of D-033 (card) and D-035 (liveness clip). Media validation rejects malformed uploads with a stable `CaptureRejected.code`. Card routes then call `service.admission.assess_card`: quality and document support/side feedback is returned as `CardAdmission` and persisted inside `once()`. The wizard has distinct retake, unsupported replacement, uncertainty/review and outage paths. Admission is checked again by the onboarding service.

| Module | What |
|---|---|
| `card.py` | `ingest_card`: a JPEG / PNG frame, stored unchanged (re-encoded only to drop EXIF) -> `CardCapture` |
| `liveness.py` | `draw_challenge` (actions from `liveness_clip.challenge_pool`, then `straight`); `draw_flash` (colours from `liveness_clip.flash`, D-045); `ingest_clip`: the reported flash times against the plan (`FLASH_TIMING`), container, codec, resolution, the cap by demuxing, a bounded decode, frames on a fixed grid without duplicates -> `LivenessCapture` |
| `images.py` | `check_image`: format, size, orientation |

`ingest_clip` requires a nonempty flash sequence with one reported interval per drawn colour.
Each interval must be within 50% of the planned duration. The intervals must be in order,
with gaps of 0–100 ms. The last interval must end from 1,500 ms before to 500 ms after the
decoded clip's end. The extra 500 ms accounts for the offset between recorder start and the
first frame timestamp. Invalid timing is rejected with `FLASH_TIMING` before decoding.

Routes (`app/api/routes/captures.py`, applicants only):

| Route | Does |
|---|---|
| `POST /captures/card/{front,back}` | upload one card side |
| `POST /captures/liveness/sessions` | open a challenge: `{nonce, challenge: [{action, gap_ms}], flash: {colours, segment_ms, fade_ms, lead_ms}, cap_ms}`; at most `max_sessions_24h` per applicant |
| `POST /captures/liveness/sessions/{nonce}` | upload `clip` + `still` + `flash_times` (JSON `[[start_ms, end_ms], ...]` in clip time); the nonce is single-use, valid for the cap + `upload_grace_s` |

The bounds live in `thresholds.yaml` (`liveness_clip`); the challenge pool is M1's call (A-010).
Not verified yet: rotation of an iPhone MP4 (display matrix); needs one clip recorded by a team
member on Safari.
