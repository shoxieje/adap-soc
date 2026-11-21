# Action tracker

> Every action item from every meeting, in one place. Close items here, not in the meeting notes.

| ID | Raised (date / meeting) | Action | Owner | Due | Status | Notes |
|---|---|---|---|---|---|---|
| A-001 | 2026-11-10 / review | Decide D-009 (LLM) and D-013 (deploy host) | Lead | Sun 15 Nov | Done | Both decided 13 Nov |
| A-002 | 2026-11-10 / review | Join the IEEE-CIS competition; start the CelebA-Spoof download | M3 / M1 | Thu 12 Nov | Open | |
| A-003 | 2026-11-10 / review | Check every ⚠️ licence in data.md and the model registry | M1 / M3 | Fri 20 Nov | Open | |
| A-004 | 2026-11-10 / setup | Fill the team roster (names, contact, hours per week); assign M1 / M2 / M3 (D-032) | Lead | Wed 11 Nov | Done | 20 h/week each, 14 Nov; contacts not recorded |
| A-005 | 2026-11-10 / setup | Give every member access to the private repo | Lead | Thu 12 Nov | Done | All four are collaborators, 14 Nov |
| A-006 | 2026-11-10 / setup | Verify SIDTD access + licence, or choose the fallback (R-016) | M1 | Fri 13 Nov | Open | |
| A-007 | 2026-11-10 / setup | Circulate the contract skeleton so each member knows which models they fill in | Lead | Sun 15 Nov | Done | Sent to the team 14 Nov: who fills in which model |
| A-008 | 2026-11-10 / kickoff | Brief the absent member (recording or 1:1) and get their role sign-up | Lead | Thu 12 Nov | Done | M2 attended the 13 Nov sync; role in the roster |
| A-009 | 2026-11-11 / design | Decide the open points of D-034 (OCR-confirm step): where field edits live, which value the checks use, whether an edit is a warning | M2 | Wed 18 Nov (C0) | Open | |
| A-010 | 2026-11-11 / design | Agree the `LivenessCapture` handoff with the Lead (D-035: nonce, challenge order, still, timestamped frames at a fixed rate; images or storage ids) and the challenge pool #6 can verify | M1 | Wed 18 Nov (C0) | Done | #6 reads `LivenessCapture` as it is; the pool stays `turn_left`, `turn_right`, `look_up`: all three are read from the head pose of the five face landmarks (`checks/person/challenge.py`) |
| A-011 | 2026-11-11 / design | Evaluate docuSnap for card corner detection (licence, size, accuracy on synthetic CCCDs) | Lead | Fri 20 Nov | Open | D-033. Not found on npm; own detector built instead (CAP-2). Close, or name the source to compare |
| A-012 | 2026-11-13 / ownership audit | Decide D-016: pick the #7 deepfake eval set (public, no application, D-036); M3 checks the licence for data.md | M1 | Wed 18 Nov (C0) | Open | |
| A-013 | 2026-11-21 / design | Build the colour flash step (D-045): the sequence bound to the nonce and `liveness_clip.flash` in `thresholds.yaml`; the browser overlay (fades, warning line) recorded through; `flash` segments on `LivenessCapture`; the #6 flash score, `FLASH_RESPONSE_WEAK` (pass to grey only), flash-lit frames out of the passive score and pose labels | Lead | Fri 4 Dec (C2) | Open | Next session. Tell M2: no new policy rule (#6 grey is already AMBER) |
| A-014 | 2026-11-21 / design | Record live, print and screen-replay clips with the flash step for the #6 flash threshold (D-036 written consent per member) | All consenting members; Lead runs it | Fri 4 Dec (C2) | Open | After A-013's capture side works. The same clips set #6's head-turn bounds and check `SAME_PERSON` (0.3) on turned peak frames, where ArcFace scores lower |
