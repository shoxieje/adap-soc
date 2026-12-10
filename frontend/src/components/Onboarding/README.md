# Onboarding wizard

**Owner:** Lead.

Consent → card front admission → card back admission → liveness selfie → result. The captures are real: each goes
to `/api/v1/captures` (backend `ekyc/capture/`) and comes back as a capture id. Submitting sends
those ids to the onboarding API (`/api/v1/onboarding/sessions`), polls until checks finish, and
submits new card captures via `POST .../{case_id}/card` when R1b asks for a retake.

**Demo:** with `DEMO_SAMPLES_DIR` set, "Dùng hồ sơ mẫu" picks a prepared applicant whose images
stand in for the camera (`SampleStep`); "Chạy tự động" (`autoplay.ts`, `AutoplayBar`) plays every
sample in turn, each as a new applicant, pressing the buttons and holding each outcome a few
seconds. The captures, checks, policy and review queue run as for anyone.
`frontend/scripts/record-demo.ts` records the whole demo (customer and staff) as a video.

Everything computed in the browser is **guidance only** (D-033): it never becomes a check and
is never uploaded. The server re-derives everything (#1, #4-#7).

| Module (`camera/`)               | What                                                                                                                                                                                                                          |
| -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cardModel.ts`                   | The card's corners from DocCornerNet (scanic-ml, MIT) on a tight crop of the guide: the first detector                                                                                                                        |
| `cardDetect.ts`                  | The fallback: Sobel → oriented Hough → quads on the ID-1 aspect, edge support and edge contrast                                                                                                                               |
| `cardQuality.ts`                 | On the straightened card: blur effect of the text tiles, exposure, glare blobs                                                                                                                                                |
| `cardHints.ts`                   | Corner tracking, the one hint to show (in priority order), the best-frame score                                                                                                                                               |
| `faceHints.ts`, `faceMeasure.ts` | Selfie: pose (matrix size, landmark direction), framing, light on the face, sharpness, soft glasses / mask cues                                                                                                               |
| `liveness.ts`                    | The challenge as the browser runs it: pre-roll, the server's steps, completion (advances the prompt only), discards; a timed mode without the face model; then the colour flash (D-045), which `CaptureStep` paints and times |
| `recorder.ts`                    | `MediaRecorder`: VP8 WebM on Chrome, H.264 MP4 on Safari                                                                                                                                                                      |
| `sampler.ts`, `debounce.ts`      | ~8 samples a second tied to video frames; hints shown after 2 samples and held 600 ms                                                                                                                                         |

Card: the whole card must sit inside the on-screen rectangle (every corner, within 5% of its
width) and fill 80-105% of its width; otherwise "Move the card into the frame", "Move closer" or
"Move back". After ~1.25 s of hint-free samples the best-scored frame is uploaded whole
(uncropped, JPEG 0.95). The shutter appears after 20 s. Selfie: when framed, the server opens a
session (`{nonce, challenge, cap_ms}`), the challenge is recorded as one clip with a still
grabbed at "look straight", and both are uploaded against the nonce.

**Tuning:** every threshold is an initial guess. In a dev build the overlay shows the numbers
and "save log" downloads a JSONL of per-sample measures (numbers only). Tune on a mid-range
Android phone, an iPhone and a 720p laptop webcam. `bun test src` runs the unit tests.

Not verified yet on a real device: the card detector on real backgrounds, the head-pose
directions, Safari's MP4 rotation on the server.

`CardRecovery` renders server admission feedback and requires an explicit retry. Unsupported
inputs request a supported replacement; uncertain inputs and outages offer human review.
The server enforces the recovery budget. A review request submits available card references
without collecting more biometrics, through `sendOnce()`. The same admission contract applies
to prepared samples. A `recovery_version` preserves replacement captures across repeated polls.
