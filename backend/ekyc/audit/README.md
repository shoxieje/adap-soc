# audit

**Owner:** M2.

Hash-chained append-only audit log (`log.py`) and Postgres verifier CLI (`verify.py`, invoked by `make verify-audit`, S-11, S-15, E6). `app/stores/audit.py` provides `SqlAuditLog` over `audit_event` and PDPA-erasable `audit_payload` serialized with `pg_advisory_xact_lock`.

**Contract:** `ekyc/contracts/audit.py`. Payloads live in `audit_payload` referenced by `payload_ref` and `payload_hash`; `erase_payload()` sets the JSONB column to `NULL` without breaking `verify_chain()`. No raw images or full ID numbers in the log.
