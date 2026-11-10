# checks/attempts: #10

**Owner:** M2.

Rules over the `ApplicantProfile` history (sessions, attempts, devices): retry bursts, the same
ID number with many faces or devices, more than `attempts_per_id_number_24h` attempts.

**Contract:** a flagged pattern is non-`pass` (policy R4: AMBER, RED with R1/R2).
