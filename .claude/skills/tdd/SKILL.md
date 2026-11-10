---
name: tdd
description: Test-first, one vertical slice at a time. Use when building behaviour, fixing a bug or preserving a contract through a refactor in the backend, or when someone mentions tests, red-green or a regression test.
---

# Test-driven development

For a bug fix, the regression test fails before the fix and passes after it. For a
behaviour-preserving refactor, pin the contract with a test that passes before and after. Use the
red-green loop below when behaviour changes.

## Seams

A **seam** is the public place a test observes behaviour without reaching inside. Before the first
test, name the seams and use the highest one that reaches the behaviour:

- `ekyc.service.run_onboarding()`: the whole onboarding path, stubs and all;
- a check's `run(CheckInput, CheckThreshold) -> CheckResult`;
- `ekyc.policy.engine.evaluate()` for anything about outcomes and rule traces;
- an API route through FastAPI's `TestClient` (integration: needs Postgres, `tests/integration/`).

Anything about the LLM layer is tested with a scripted `LLMClient` (a class with a `structured()`
method that returns a fixed answer), never a real provider.

## A good test

- Reads like a rule: `test_r2b_deepfake_alone_is_never_red`. The name says what, never how.
- Goes through the seam and survives a refactor.
- Expects a value from an independent source: a literal, a worked example, architecture §6, the
  dataset's label. Never the same arithmetic the code does.
- A rule that must hold for every input is a property test (`hypothesis`), like
  `tests/safety/test_policy_properties.py`.
- Fast tests go in `backend/tests/unit/` or `tests/safety/`: no network, no database, no model
  weights, no dataset. A test that needs weights or data is an eval, not a unit test.
- Synthetic data only. No real names, ID numbers or faces in fixtures.

## The loop

1. One test at one seam. Run it (`cd backend && uv run pytest tests/unit -k <name>`) and watch it
   fail for the right reason.
2. The least code that passes it. Nothing for the next test.
3. Run it green, then `make check`.
4. Next slice.

Writing every test first and then all the code is a horizontal slice: it tests an imagined
shape. One test, one implementation, repeat.
