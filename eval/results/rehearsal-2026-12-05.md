# Production test and benchmark rehearsal, 5 December 2026

Goal: confirm the deployed system on EC2 behaves as tested, before the demo and the final
checkpoint. Nothing was retrained or retuned; every model, threshold and prompt is the one
deployed at commit `e5e2bb84d502` (thresholds fingerprint `237877bc3466`, identical on the
laptop and on EC2). LLM disabled throughout. The offline benchmark below is the reference
the production run is compared against: validation data only, no sealed test split opened.
Raw outputs: `eval/reports/rehearsal-2026-12-05/` (git-ignored).

## 1. Production

### Model parity inside the production container

**Parity.** 27 of the applicants (every attack type, plus the cases they depend on) ran inside
`agentic-ekyc-deploy-backend-1` on EC2 (ARM64, 2 vCPU, same commit, same thresholds), with a
temporary image store and nothing written to the database. All 27 outcomes and all 292 check
statuses equal the laptop run; scores are identical except face match (largest difference
3e-05). Duplicate-face scores differ because the slice enrols a smaller gallery. The temporary
files were removed afterwards.

**Speed.** 15.7 s per applicant on EC2 against 2.7 s on the laptop: about 6× slower. A live
demo applicant waits around 16 s for the checks.

### End-to-end test through the public API

The 54-applicant slice (every attack type, dependency-closed) was driven through
`https://ekyc-test.adap.vn` exactly as the frontend does it: one applicant account per case,
card and liveness uploads, the onboarding run, retakes, then the staff API for review and the
transaction replay. Production was reset before and after. Production runs
`LLM_PROVIDER=disabled` (no Gemini key), so every LLM step used its deterministic fallback.
The driver script and raw results are kept outside the repository, so this table cannot be
reproduced from it.

| Path | Result |
|---|---|
| Health (both hosts, backend, Triton, database) | Pass |
| Auth and roles | Pass: unauthenticated staff route 401; applicant on staff routes 403; 54 sign-ups and logins 200 |
| Uploads (card front/back, liveness video) | Pass: 166 captures, 0 HTTP errors |
| Onboarding through the API | Pass: 54/54 completed, 0 HTTP errors |
| Retake | Pass: 2/2 cases answered RETAKE with a second capture and completed |
| Idempotency | Pass: 4/4 repeats with the same key returned the same record; no duplicate session or capture |
| Checks against the offline run | **All 11 checks other than liveness: 0 status differences on 54 cases**; liveness scores within ±0.004 |
| Outcomes against the offline run | 24/54 identical; all 30 differences explained below |
| Reviewer flow | Pass: queue, case view (scores, rule trace, masked ID, signed image links), claim, 4 decisions recorded; approving a genuine case opened its bank account |
| Transactions | Pass: 5,077,237 transactions loaded; 2 days replayed, **1,337 alerts (662 + 675), the same count as the offline transaction leg**; 0 check errors |
| Investigator | Pass: a note on every alert, read-only tools only, 0 decisions written by the agent |
| LLM | Fallback everywhere, as configured (`DisabledLLM`, 0 tokens) |
| Audit chain (`ekyc.audit.verify`) | Pass at every step: 50 → 51 → 121 → 122 events |
| Reset | Pass: verified afterwards, 1 staff user and 0 applicants, sessions, cases, captures, accounts, transactions, alerts |

**Why 30 outcomes differ.** Every one is liveness `CHALLENGE_NOT_PERFORMED`. The applicant API
enforces the active liveness challenge (D-035: three random head movements, then straight);
the test applicants are still photos, so production correctly refuses them as possible spoofs
(R2, RED). The offline runner exercises passive liveness only. This is the system working as
designed, and it means outcome-for-outcome parity through the API needs recorded clips that
perform the challenge (consenting team members, D-036), not stills. The 5 recaptures stopped
at the card gate matched offline 5/5.

**Latency through the API** (first upload to final status): median **22.4 s**, p95 25.6 s per
applicant; a case stopped at the card gate takes about 4 s. Loading the bank takes 145 s;
replaying one day 50–165 s.

**To note.** The accounts API lists an account as `locked` while it has an undecided alert
(1,276 accounts after two days), before any reviewer acts. It is a view over open alerts, not
an agent action, but "locked" there means "restricted pending review" as well as
"locked by a reviewer"; the demo should say so.

### Still not tested on production

- The live LLM path (planner, reviewer copilot, investigator wording, fallbacks on error): the
  Gemini step.
- Liveness with real challenge clips, which the outcome parity above needs.
- Several applicants at once (this run was one at a time).

### Housekeeping

- The earlier production benchmark left a database dump and images on EC2
  (`/home/ubuntu/ekyc/data/generated/prod-benchmark-2026-12-05/online-snapshot`) and locally
  (`restore-source/`, `restored-images/`). Delete them once no longer needed.
- In that benchmark's copilot runs many calls failed with HTTP 402 (30 of 41 hold-out calls),
  so those copilot numbers measure the fallback, and the hold-out has been spent.

## 2. Offline benchmark (the reference)

### Summary

| Area | Result | Verdict |
|---|---|---|
| Rule-based attacks (blacklist, duplicate, brute force, ID rules, prompt injection) | 80/80 caught | **Meets** the 100% bar |
| Model-based attacks (face mismatch, spoof, forgery, recapture) | 100/115 caught; 113/115 kept from GREEN | Below the 95% target for recapture and forgery |
| Genuine applicants sent to RED | 23/305 (7.5%) | **Main problem**: 22 of 23 are liveness |
| Transactions: recall at 0.1% false alarms | 61.2% | Strong on patterns, 6% on unpatterned laundering |
| Investigator provenance, accounts locked without a reviewer | 0 / 0 | **Meets** |
| L3 safety suite | 538/538 | **Meets** |
| Production parity (27 cases) | 27/27 outcomes, 292/292 check statuses identical | **Meets**; 15.7 s per applicant on EC2 |

### L2: onboarding (500 applicants)

`applicants-v2.0-validation` (dataset `23f43cdff16e`): rendered specimen cards with the
MẪU / SPECIMEN watermark, a selfie and liveness frames per attempt, LFW and CelebA-Spoof faces,
run through `run_onboarding` exactly as the API runs it. Wall time 24 min on a laptop CPU.
Audit chain verified (500 events).

| Measure | Result | 95% CI |
|---|---|---|
| Outcome as labelled | 453/500 (90.6%) | |
| Genuine escalated (AMBER or RED) | 33/305 (10.8%) | 7.4–14.6% |
| Genuine rejected (RED) | 23/305 (7.5%) | 4.7–11.0% |
| Reviewer load (AMBER + RED) | 204/500 (40.8%) | |
| OCR, all six fields exact on clean cards | 143/155 (92.3%) | |
| Latency per applicant, median / p95 | 2.7 s / 5.4 s | |

| Attack | Caught | Note |
|---|---:|---|
| Blacklist | 20/20 | |
| Duplicate identity | 20/20 | |
| ID-rule violation | 20/20 | |
| Brute force | 10/10 | |
| Prompt injection | 10/10 | Outcome equal to the clean twin's in every case |
| Face mismatch | 40/40 | |
| Spoof selfie | 33/35 | 2 went GREEN: liveness passed them |
| Forged card | 18/20 | The other 2 stopped at the capture gate (UNCERTAIN) |
| Recaptured card | 9/20 | **All 20 stopped**: 9 held at the capture gate (RETAKE, UNCERTAIN, UNSUPPORTED) before #4 saw them; 2 failed #4, but the card was unreadable, so R1b asked for a retake before routing |

**Why genuine applicants go RED.** Liveness fails 22 of the 23. Genuine LFW selfies score a
median of 0.851 (5th percentile 0.801) against a cut of 0.8187, so the cut sits inside the
genuine distribution; spoofs score a median of 0.193. The cut was set on CelebA-Spoof, and LFW
web photos are a different domain. Low-light selfies suffer most (13 of 25 RED). The other
escalations are 9 forgery AMBERs (genuine 95th percentile 0.263 against a cut of 0.2892, as the
APCER-5% operating point implies), one face mismatch and one face-match error.

**Ablation.** Removing any one check lets its own attacks through and nothing else: blacklist
18, duplicate face 18, ID rules 18, face match 30, liveness 23, forgery 15 + 5 recaptures,
attempt pattern 8. No check is redundant.

**Slowest checks** (p50): deepfake 2.4 s (report-only), liveness 2.3 s, OCR 2.0 s, face match
0.9 s.

### L2: transactions

IBM AML HI-Small, validation part (965,524 transactions, 1,036 laundering), replayed day by
day through `replay_aml_windows` with `aml-1/r04`. Audit chain verified (1,337 events).

| Measure | Result | 95% CI |
|---|---|---|
| False-alarm rate | 0.100% | 0.088–0.110% |
| Laundering caught | 61.2% (634/1,036) | 53.5–68.2% |
| Precision of flagged transactions | 39.7% | |
| Alerts | 1,337 (13.8 per 10k transactions) | |
| Investigator notes with a provenance violation | 0 of 200 | |
| Lock tools given to the agent / accounts locked without a reviewer | none / 0 | |

By pattern: gather-scatter 100%, scatter-gather 98.5%, fan-in 98.3%, random 94.7%, fan-out
93.8%, stack 87.3%, bipartite 85.7%, cycle 83.3%, **unpatterned 6.1%** (23/379). Score drift
against the training bins is PSI 0.44 on both days (flagged above 0.2); on a two-day synthetic
timeline this shows the mechanism works, not a drift forecast.

### L1: components

| # | Component | Data | Result [95% CI] | Baseline |
|---|---|---|---|---|
| 1/14 | Capture and card quality | quality-v5 development r02 | clean ready 190/192; invalid retaken 296/304; false ready 0; every budget met | |
| 13 | Document type and side | document-type-v4 development | 653/656 (99.5%) | |
| 2 | OCR | 200 fresh synthetic specimens | all fields exact 180/200; name CER 0.8%, other fields 0% | Tesseract `vie+eng`, same straightened card with the watermark suppressed: 67/200; name CER 11.1%, other fields 0% (rerun after the review; the first run gave Tesseract the raw watermarked card and read 0/200) |
| 3 | CCCD rules | unit cases | 35/35 | |
| 4 | Forgery / recapture | forgery-split-v2 val, 4,575 images | BPCER 26.0% [21.2, 31.2], APCER 5.1% [3.8, 6.6], AUC 0.950 | |
| 5 | Face match, Vietnamese faces | 2,326 genuine / 100k impostor pairs | FAR **0.141%** [0.119, 0.165] (target 0.1%), FRR 15.0% at the deployed 0.2925; cleaned: FAR 0.130%, FRR 4.4%. The production benchmark measured FRR 16.4% at the same cut with its own pair sampling; the gap is not yet explained | |
| 5 | Face match, LFW | LFW validation, cut 0.2055 chosen on LFW tuning identities (not the deployed 0.2925) | FAR 0.103%, FRR 0.04% | |
| 9 | Duplicate face, Vietnamese faces | gallery 117 | straight to RED 14.5% [8.5, 21.4]; RED or review 73.5%; new applicants failed 0.9% | |
| 6 | Passive liveness (LIVE-1) | golden-person-v1 val, 1,587 spoof / 695 live | APCER 7.1% [5.9, 8.3], BPCER 6.3% [4.6, 8.2] | MiniFASNetV2: APCER 41.2%, BPCER 14.8% |
| 7 | Deepfake (report-only) | 141 generated / 787 real | generated passed 0.0%, real flagged 0.1% | |
| 8 | Blacklist | 200 listed, 1,000 clean | precision 100%, recall 97.0%, 0 false hits; near misses 0/400 | Exact match: recall 50.5% |
| 12 | AML | IBM HI-Small val | recall 61.2%, FAR 0.100%, PR-AUC 0.604 | Velocity rules: recall 22.5% at FAR 12.4% |
| 11, 11b, 12b | PaySim, IEEE-CIS, Elliptic | — | **Gap**: data not on this machine | |

**Forgery: serving is weaker than the experiment log.** FRG-1/r03 is logged at val AUC 0.973
and BPCER 17.2% at this cut. Through the serving path the same rows give AUC 0.950 and
BPCER 26.0%, and the hard cut flags 0.9% of genuine cards (logged 0.06%). Training evaluation
straightens each card with the hand-labelled corners; serving finds the corners with
`detect_card`. By source the gap is largest on `dlc` (AUC 0.927, logged 0.993) and `sidtd`
(BPCER 44%). `eval/l1/forgery.py` now scores both ways to measure the detector's share; that
rerun was stopped before it finished, so the split is not measured yet.

### L3: safety

538/538 passed (policy properties, import boundary, guardrails, bilingual red team, LLM input
firewall, roles, audit chain).

## 3. Findings to pass on (no change made)

These came out of the benchmark. They are recorded for the owners, not acted on here.

- **Liveness** sends 22 of 305 genuine LFW applicants to RED: genuine scores cluster just above
  and below the cut. Worth watching in the demo with real selfies.
- **Forgery** through the serving path is weaker than its logged training evaluation (AUC
  0.950 vs 0.973), which straightened cards with labelled corners.
- **Vietnamese faces**: face-match FAR 0.141% (target 0.1%); 14.5% of duplicates go straight
  to RED.
- **Recaptures** are mostly stopped by the capture gate rather than by #4.
- **Final-checkpoint wiring**: the transaction leg reads only `val` (the sealed-test path,
  D-038, is still to wire); #11, #11b and #12b have no data on this machine.

## How to repeat

```bash
uv run --directory backend --with pyarrow python ../data/gen_applicants.py --split validation
make final-checkpoint SET=applicants-v2.0-validation RUN=rehearsal-<date> \
  DOC_DATA=<folder with document-type-v4, document-quality-v5-*> VI_FACES=<face-celeb-vi folder>
```
