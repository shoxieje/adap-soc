import importlib

from sqlmodel import SQLModel


def test_ekyc_models_are_registered_for_alembic() -> None:
    importlib.import_module("app.models")
    assert {"ekyc_case", "ekyc_audit_event", "ekyc_applicant_profile"} <= set(
        SQLModel.metadata.tables
    )
