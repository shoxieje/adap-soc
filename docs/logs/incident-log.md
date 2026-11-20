# Incident log

> Anything that broke on the deployed demo or in a final-checkpoint run, and any breach of a hard rule in AGENTS.md. Sev1/2 → postmortem within 48 h.

| ID | Date | Sev | What broke | Impact | Fix | Follow-up (action / new test case) | Owner |
|---|---|---|---|---|---|---|---|
| INC-001 | 2026-11-19 | 2 | Photos of a real person's CCCD (`CCCD_Template/template/cccd_temple*.jpg`; the back shows the machine-readable lines with full name, ID number and date of birth) and LFW face images were committed on M1's branches `nguyenquangvu` and `m1/fix-feedback`, and copied to the course repo P-163 when the branches moved there on 2026-11-19. Never on `main` | Real citizen data visible to everyone with access to P-163 for a few hours (AGENTS.md hard rule: no real citizen data; no datasets in git) | Both branches deleted from P-163 on 2026-11-19; no branch or PR ref on P-163 holds the files | Delete both branches and PR refs #20, #28 on the first repo (needs GitHub Support, or deleting that repo); M1 re-pushes the checks without `CCCD_Template/`; pushes to P-163 go branch by branch after a content check | Lead |
