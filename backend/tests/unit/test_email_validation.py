from typing import Any
from unittest.mock import patch

import email_validator
import pytest
from pydantic import ValidationError

from app.core.email_validation import EmailValidationError, validate_email_address
from app.models import UserCreate, UserRegister, UserUpdate


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("nguyen.vu@gmail.com", "nguyen.vu@gmail.com"),
        ("  Nguyen.Vu@Gmail.COM  ", "nguyen.vu@gmail.com"),
        ("student@vinuni.edu.vn", "student@vinuni.edu.vn"),
        ("reviewer.one+aml@bank.vn", "reviewer.one+aml@bank.vn"),
        ("user@outlook.com", "user@outlook.com"),
        ("khach@example.com", "khach@example.com"),
        ("ops@sub.company.co.uk", "ops@sub.company.co.uk"),
    ],
)
def test_validate_email_accepts_and_normalizes_valid_addresses(
    raw: str, expected: str
) -> None:
    assert validate_email_address(raw) == expected


@pytest.mark.parametrize(
    "bad_email",
    [
        "",
        "   ",
        "not-an-email",
        "a..b@gmail.com",
        ".abc@gmail.com",
        "abc.@gmail.com",
        "a b@gmail.com",
        "aaaaaaaaaaa@g.cam",
        "user@g.com",
        "user@a.vn",
        "user@x.io",
        "user@domain.cam",
        "user@domain.con",
        "user@domain.cmo",
        "user@fake.invalid",
        "probe@example.invalid",
        "user@gamil.com",
        "user@gmial.com",
        "user@gmail.co",
        "user@gmail.con",
        "user@gmail.cm",
        "user@yaho.com",
        "user@outlok.com",
        "user@hotmial.com",
        "user@mailinator.com",
        "user@yopmail.com",
        f"{'a' * 65}@gmail.com",
        f"{'a' * 60}@{'b' * 200}.com",
    ],
)
def test_validate_email_rejects_invalid_typo_and_fake_addresses(bad_email: str) -> None:
    with pytest.raises(EmailValidationError):
        validate_email_address(bad_email)


def test_validate_email_deliverability_check_rejects_undeliverable_domain() -> None:
    real = email_validator.validate_email

    def fake(email: str, **kwargs: Any) -> Any:
        # syntax pass goes through; only the deliverability (DNS) pass fails
        if kwargs.get("check_deliverability"):
            raise email_validator.EmailUndeliverableError(
                "The domain name nonexistent-xyz.com does not exist."
            )
        return real(email, **kwargs)

    with patch(
        "app.core.email_validation.email_validator.validate_email", side_effect=fake
    ) as mocked:
        with pytest.raises(EmailValidationError, match="không thể nhận thư"):
            validate_email_address(
                "user@nonexistent-xyz.com", check_deliverability=True
            )
    assert any(c.kwargs.get("check_deliverability") for c in mocked.call_args_list)


def test_user_input_models_enforce_strict_email_validation() -> None:
    with pytest.raises(ValidationError):
        UserRegister(email="aaaaaaaaaaa@g.cam", password="VnEkyc2026")
    with pytest.raises(ValidationError):
        UserCreate(email="user@gamil.com", password="VnEkyc2026")
    with pytest.raises(ValidationError):
        UserUpdate(email="user@g.com")

    reg = UserRegister(email="  User.Name@Gmail.COM ", password="VnEkyc2026")
    assert reg.email == "user.name@gmail.com"
