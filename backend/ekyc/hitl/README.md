# hitl: human in the loop

**Owner:** M2 (screens: Lead). Not built yet (W2: queue + case view v0; W3: decisions + reason codes).

Review queue, `Case` lifecycle (open -> in_review -> decided), reviewer decisions with reason
codes. Routes live in `backend/app/api/routes/`; this package holds the lifecycle logic.

**Contract:** decision endpoints require the reviewer role (S-12). A reviewer `Decision` has
`decided_by="reviewer"`. AMBER/RED never reaches "activated" without one (S-7). Never imports
`ekyc.agent`.
