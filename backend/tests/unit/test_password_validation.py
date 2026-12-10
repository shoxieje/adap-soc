from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.password_validation import (
    PasswordValidationError,
    validate_password_strength,
)
from app.models import (
    NewPassword,
    UpdatePassword,
    UserCreate,
    UserRegister,
    UserUpdate,
    UserUpdateMe,
)


@pytest.mark.parametrize(
    "valid_pw",
    [
        "StrongPass1",
        "MySecur3!Pass",
        "VnEkyc2026",
        f"Aa1{'x' * 125}",  # exactly 128 chars
    ],
)
def test_validate_password_strength_accepts_strong_passwords(valid_pw: str) -> None:
    assert validate_password_strength(valid_pw) == valid_pw


@pytest.mark.parametrize(
    "weak_pw",
    [
        "",
        "        ",  # 8 spaces
        "\t\t\t\t\t\t\t\t",
        "  StrongPass1",  # leading space
        "StrongPass1  ",  # trailing space
        "Short1A",  # 7 chars
        f"Aa1{'x' * 126}",  # 129 chars (>128)
        "12345678",  # digits only / common
        "1234567890",
        "aaaaaaaa",  # repeated single char
        "password",  # lowercase only / common
        "password123",  # missing uppercase
        "PASSWORD123",  # missing lowercase
        "PasswordOnly",  # missing digit
        "Admin123",  # common weak password
        "Strong\nPass1",  # control character
    ],
)
def test_validate_password_strength_rejects_weak_and_whitespace_passwords(
    weak_pw: str,
) -> None:
    with pytest.raises(PasswordValidationError):
        validate_password_strength(weak_pw)


def test_user_and_password_models_enforce_strength_and_trim_full_name() -> None:
    for bad in ("        ", "12345678", "password123", "ALLUPPER123"):
        with pytest.raises(ValidationError):
            UserRegister(email="user@gmail.com", password=bad, full_name="Nguyen Van A")
        with pytest.raises(ValidationError):
            UserCreate(email="user@gmail.com", password=bad)
        with pytest.raises(ValidationError):
            UserUpdate(password=bad)
        with pytest.raises(ValidationError):
            NewPassword(token="tok", new_password=bad)
        with pytest.raises(ValidationError):
            UpdatePassword(current_password="oldpassword", new_password=bad)

    # Whitespace-only full_name is rejected when supplied on signup/update, and padded names are trimmed.
    reg = UserRegister(
        email="user@gmail.com",
        password="StrongPass1",
        full_name="  Nguyễn Văn A  ",
    )
    assert reg.full_name == "Nguyễn Văn A"

    me = UserUpdateMe(full_name="  Nguyễn Thị Thanh Phương Quyên  ")
    assert me.full_name == "Nguyễn Thị Thanh Phương Quyên"

    with pytest.raises(ValidationError):
        UserRegister(email="user@gmail.com", password="StrongPass1", full_name="   ")
