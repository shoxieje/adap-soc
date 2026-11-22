# hitl: human in the loop

**Owner:** M2 (screens: Lead).

`store.py` defines the domain store protocols (`CaseStore`, `DecisionStore`, `InvestigationNoteStore`) and in-memory reference implementations held to `tests/unit/test_case_store_contract.py`; `app/stores/cases.py` provides the Postgres SQL stores on `review_case`, `decision`, and `investigation_note`. Reviewer decision service logic lives in `ekyc.service.review`; the routes are `app/api/routes/cases.py` (`GET /cases`, `GET /cases/{id}`, `POST /cases/{id}/claim`, `POST /cases/{id}/decision`).

**Contract:** decision endpoints require the reviewer role (S-12). A reviewer `Decision` has
`decided_by="reviewer"`, `reviewer_id`, `reason_code`, and `action` (`approve` / `reject` /
`request_documents`). AMBER/RED never reaches "activated" without one (S-7). Never imports
`ekyc.agent`.
