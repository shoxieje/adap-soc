---
name: diagnosing
description: A disciplined loop for hard bugs and regressions. Use when something is broken, failing, flaky, slow or wrong, when someone reports a bug, or when a first fix did not hold.
---

# Diagnosing

No theory before a loop that goes **red** on this bug. Skip a phase only with a stated reason.

Redact every secret in what you show (`<REDACTED>`). Never paste real personal data.

## 1. A tight loop

One command, already run, that drives the real code path and shows the exact symptom. Ways in,
roughly in order:

1. A failing pytest at the seam that reaches it (`cd backend && uv run pytest tests/unit -k <name>`).
2. A direct call through the service layer: `uv run python -c "from datetime import date; from ekyc.service import run_onboarding; print(run_onboarding('case-1', as_of=date(2026, 11, 18), card_retakes=0))"`.
3. `curl` against the running API (`:8000`) with the request the frontend sends.
4. A failing `lint-imports` (`cd backend && uv run lint-imports`), which prints the import chain.
5. A bisection: `git bisect run` a script when it worked at a known commit.
6. A differential: the same input through two versions, two thresholds files, or LLM on vs off.

Make it **tight**: seconds, deterministic, unattended. A flaky bug: raise the reproduction rate
(loop it, fix the seed, narrow the timing) until it is debuggable.

If no loop can be built, stop and say what you tried, and ask for what is missing.

**Done when** you can show the command and its red output.

## 2. Reproduce and minimise

Confirm the loop shows the reported failure, not a nearby one. Cut inputs, steps and data one at
a time, re-running each time, until every remaining piece is load-bearing.

## 3. Hypothesise

Three to five ranked hypotheses, each falsifiable: "if X is the cause, changing Y makes it go
away". Show the list before testing.

Known local causes to rule out early: a missing `.env` (anything importing `app.main`); a stale
`.venv` after a lockfile change (`make install`); a changed `thresholds.yaml`; a stub check still
bound where you expected the real one (`ekyc/checks/*/__init__.py`).

## 4. Instrument

One variable at a time, each probe tied to a prediction. Tag every debug line `[DEBUG-xxxx]` so
cleanup is one grep. For a performance problem, measure a baseline first (`latency_ms` in the
`CheckResult`s, a timing harness), then bisect.

## 5. Fix with a regression test

At a seam that exercises the real bug pattern (the `tdd` skill), write the test first, watch it
fail, fix, watch it pass, then re-run the original loop. If no correct seam exists, say so.

## 6. Clean up

- [ ] The original loop is green, and `make check` is green.
- [ ] The regression test passes, or the missing seam is written down.
- [ ] No `[DEBUG-` left (grep it). No throwaway harness left in the repo.
- [ ] The cause that proved true is stated in the report and the PR description.
- [ ] A safety bug (a match claim, LLM arithmetic, a decision without policy or reviewer) also
      gets an L3 test case and an incident-log row.
