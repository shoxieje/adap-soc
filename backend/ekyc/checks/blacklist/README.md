# checks/blacklist: #8

**Owner:** M1 (M3 consulted).

Fuzzy match (rapidfuzz) of normalised name + DOB (+ ID when present) against a simulated
sanctions-format list (OFAC / UN format). Normalise: lowercase, strip diacritics, collapse
whitespace. Baseline B2: exact match.

**Contract:** a hit is `hard_fail` (policy R1). `evidence` names the matched row id, never the
applicant's full name.
