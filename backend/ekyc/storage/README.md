# storage: encrypted image store

**Owner:** Lead. Not built yet (W2).

Card and selfie images encrypted at rest (AES-GCM, key from env / secret manager), stored on a
local volume or MinIO. The database and every contract hold references only. Retention job and
delete-on-request (PDPA). Tables and migrations stay in the template's `app/models.py` +
Alembic.

**Contract:** nothing outside this package sees raw image bytes except the checks that need them.
Never reachable from `ekyc.agent` (import boundary).
