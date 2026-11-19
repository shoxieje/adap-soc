# Weekly sync (W1) · 2026-11-17

> Add a row to the [meeting log](../../docs/logs/meeting-log.md)
> Decisions → [decision log](../../docs/logs/decision-log.md) · Actions → [action tracker](../../docs/team/action-tracker.md)

**Time:** · **Facilitator:** Nguyễn Ngọc Quang · **Notes:**
**Attendees:** All members (Nguyễn Ngọc Quang, Nguyễn Quang Vũ, Nguyễn Công Huy, Lê Quang Huy)
**Absent:** None
**Purpose:** Each member shows the work done so far; check it against the W1 row of the roadmap.

**Sprint:** S1 (W1 Skeleton, 16–20 Nov) · **Next checkpoint:** C0, Wed 18 Nov

## Work shown

### Lead: Nguyễn Ngọc Quang (frontend, auth / roles, deploy, CI, review)
- **Frontend:** app shell with role landing pages and a mock review dashboard ([#2](https://github.com/shoxieje/agentic-ekyc-AML/pull/2)); full-bleed live camera capture with the selfie liveness sequence ([#3](https://github.com/shoxieje/agentic-ekyc-AML/pull/3)); monochrome UI, applicant and staff apps split by host, roles enforced on the server (D-037, [#9](https://github.com/shoxieje/agentic-ekyc-AML/pull/9)).
- **Capture pipeline:** the capture wizard and its handoff to M1 and M2: `CardCapture`, `LivenessCapture`, storage loaders, `make_capture.py`, idempotent writes (D-033, D-035, D-039, [#4](https://github.com/shoxieje/agentic-ekyc-AML/pull/4), [#16](https://github.com/shoxieje/agentic-ekyc-AML/pull/16)).
- **Product and decisions:** PRD v1 ([#5](https://github.com/shoxieje/agentic-ekyc-AML/pull/5)); deploy host (D-013, [#6](https://github.com/shoxieje/agentic-ekyc-AML/pull/6)) and deploy for the demo only ([#15](https://github.com/shoxieje/agentic-ekyc-AML/pull/15)); LLM choice (D-009, [#8](https://github.com/shoxieje/agentic-ekyc-AML/pull/8)); training convention and weights location (D-038, [#10](https://github.com/shoxieje/agentic-ekyc-AML/pull/10), [#11](https://github.com/shoxieje/agentic-ekyc-AML/pull/11)); ownership audit and "members own the how" ([#7](https://github.com/shoxieje/agentic-ekyc-AML/pull/7), [#12](https://github.com/shoxieje/agentic-ekyc-AML/pull/12)).
- **Safety fixes:** `StubCheck` returns `error`, so a case on stubs goes to review, never GREEN ([#22](https://github.com/shoxieje/agentic-ekyc-AML/pull/22)); L1 metrics refuse an unknown direction and a NaN threshold ([#19](https://github.com/shoxieje/agentic-ekyc-AML/pull/19)).
- **Review:** reviewed M1's [#20](https://github.com/shoxieje/agentic-ekyc-AML/pull/20) (7 changes requested); reverted the direct push of `backend/Proj_test/` to `main` ([#21](https://github.com/shoxieje/agentic-ekyc-AML/pull/21)).
- **Actions closed:** A-001, A-004, A-005, A-007, A-008.

### M1: Nguyễn Quang Vũ (identity checks, generators)
- Opened [#20](https://github.com/shoxieje/agentic-ekyc-AML/pull/20): `gen_cccd.py` (synthetic watermarked cards) and `gen_applicants.py`, first versions of checks #1–#7 and #9, an applicant manifest and test scripts.
- Review outcome: changes requested before merge. Real CCCD photos and LFW images were in git, the face checks read ref names that `CheckInput` does not carry, a `"male"` / `"female"` match bug in the CCCD rules, the full ID number in evidence, placeholder checks returning `pass`.

### M2: Nguyễn Công Huy (agent, policy, case backend)
- Built an agent prototype on mock data in `backend/Proj_test/`: a LangGraph agent with Gemini, a registration flow, a mock-case generator and a tracer with a test.
- Pushed to `main` directly on 16 Nov; reverted in [#21](https://github.com/shoxieje/agentic-ekyc-AML/pull/21) (outside `ekyc/`, vendor SDK without `LLMClient`, the agent sets `APPROVED` itself). Merged again as [#23](https://github.com/shoxieje/agentic-ekyc-AML/pull/23) on 17 Nov.

### M3: Lê Quang Huy (risk, investigation, eval harness)
- Finance tools (Decimal) and the shared L1 metrics harness ([#17](https://github.com/shoxieje/agentic-ekyc-AML/pull/17)).
- IBM AML HI-Small: frozen time split v1, loader and download script ([#18](https://github.com/shoxieje/agentic-ekyc-AML/pull/18)).
- All four M3 items in the W1 roadmap row are done.

## Progress against the W1 roadmap row
| Member | W1 items | Status |
|---|---|---|
| Lead | Template in Compose, contract walkthrough, reviewer role + route guards, CI on PRs, capture wizard v0 | Done |
| M1 | `gen_cccd.py` v0 (watermarked), face identity split, InsightFace local, `gen_applicants.py` v0 | In review (#20) |
| M2 | LangGraph graph with stub checks on the Postgres checkpointer; DB models + migrations for `Case`, `AuditEvent`, `ApplicantProfile`; batch runner v0 | Not started in `ekyc/`; prototype in `Proj_test/` |
| M3 | IBM AML time split, `finance_tools`, L1 metrics harness | Done |

## Action review
| ID | Owner | Status | Note |
|---|---|---|---|
| A-002 | M3 / M1 | Open | IEEE-CIS competition; CelebA-Spoof download |
| A-003 | M1 / M3 | Open | Licence check, due Fri 20 Nov |
| A-006 | M1 | Open | SIDTD access + licence, was due Fri 13 Nov |
| A-009 | M2 | Open | D-034 open points, due C0 (Wed 18 Nov) |
| A-010 | M1 | Open | `LivenessCapture` handoff, due C0 (Wed 18 Nov) |
| A-011 | Lead | Open | docuSnap evaluation, due Fri 20 Nov |
| A-012 | M1 | Open | D-016 deepfake eval set, due C0 (Wed 18 Nov) |

## Decisions
None.

## Links
- [Roadmap](../../docs/team/roadmap.md) · [RACI](../../docs/team/raci.md) · [Action tracker](../../docs/team/action-tracker.md)
