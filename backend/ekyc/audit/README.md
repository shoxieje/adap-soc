# audit

**Owner:** M2. Not built yet (W2).

Append-only, hash-chained `AuditEvent`s for every graph node, tool call, policy run and reviewer
action; `verify-audit` names the first broken link (S-11, S-15, E6).

**Contract:** `ekyc/contracts/audit.py`. Payloads are stored by reference; no raw images or full
ID numbers in the log.
