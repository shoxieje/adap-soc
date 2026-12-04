# policy

**Owner:** M2.

`engine.evaluate(case_id, results, thresholds, *, card_retakes, review_requested=False) -> Decision | DocumentRequest`: the rule table of
architecture §6 as a pure function (no I/O, no clock, no LLM). `transaction_alert()` is rule T1.
`thresholds.yaml` holds every threshold, grey zone and retry budget (schema:
`ekyc/contracts/thresholds.py`).

**Contract:** the only automatic writer of `Decision` (`decided_by="policy"`). Every decision
carries a rule trace. Its serialized `label` is a short deterministic Vietnamese reason derived
from the final-colour rule hit (a specific check reason such as blur first, then its reason flag).
`policy_version` = code version + fingerprint of the thresholds.
Properties checked in `backend/tests/safety/test_policy_properties.py` (S-14): any `hard_fail`
is never GREEN, any non-`pass` never activates, the outcome is a pure function of the inputs.

Choices the architecture table leaves open are listed at the top of `engine.py` (rule R6, the R1b
reading); they are M2's call.
There is no lock function and no auto-lock (D-008).

`DocumentRequest.kind` separates retake, unsupported replacement and uncertain recovery. Gates stop downstream checks; exhaustion/errors go AMBER, and explicit review requests can never activate. See [document admission](../../../docs/tech/document-admission.md).
