"""Attempt counting for the L2 onboarding batch (`eval/run_batch.py`), kept free of the database."""


def count_session_attempt(
    history: dict[str, set[str]], id_number: str, case_id: str
) -> int:
    """Count one attempt per case, even when a retake reruns check #10."""
    cases = history.setdefault(id_number, set())
    cases.add(case_id)
    return len(cases)
