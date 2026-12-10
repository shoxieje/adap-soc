import pytest
from pydantic import ValidationError

from app.models import UserUpdateMe


def test_user_update_me_rejects_email_change() -> None:
    with pytest.raises(ValidationError):
        UserUpdateMe.model_validate({"email": "other@gmail.com"})


def test_user_update_me_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        UserUpdateMe.model_validate({"role": "reviewer", "is_active": False})


def test_user_update_me_allows_full_name_update() -> None:
    payload = UserUpdateMe(full_name="Nguyễn Văn A")
    assert payload.full_name == "Nguyễn Văn A"
