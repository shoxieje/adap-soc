# checks/blacklist: #8

**Owner:** M2.

The seeded simulation requires a readable name, DOB and ID from OCR. It requires exact DOB
and exact ID when the row carries one. Names are case-folded, stripped of diacritics and
compared after sorting the name parts, with a one-edit typo rule. The default list has a
fabricated demo row. Baseline B2 remains exact match; validation and L1 reporting are pending.

**Contract:** a hit is `hard_fail` (policy R1). `evidence` names the matched row id, never the
applicant's full name.
