"""Password strength and profile name normalization rules.

Shared validation logic for new passwords (sign-up, password change, password
reset, admin user creation/update). Never applied to login or ``current_password``
so existing accounts can always sign in and upgrade weak passwords.
"""

from __future__ import annotations

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_FULL_NAME_LENGTH = 255

COMMON_WEAK_PASSWORDS: frozenset[str] = frozenset(
    {
        "12345678",
        "123456789",
        "1234567890",
        "00000000",
        "11111111",
        "password",
        "password1",
        "password123",
        "qwerty123",
        "admin123",
        "abc12345",
        "iloveyou",
        "changeme1",
        "welcome1",
    }
)


class PasswordValidationError(ValueError):
    """Raised when a new password does not meet strength or character rules."""


def validate_password_strength(raw: str) -> str:
    """Validate a new password: 8–128 chars, no edge whitespace/control chars,
    not common/trivial, and contains uppercase, lowercase, and a digit."""
    if not isinstance(raw, str):
        raise PasswordValidationError("Mật khẩu không hợp lệ.")
    if not raw or not raw.strip():
        raise PasswordValidationError(
            "Mật khẩu không được để trống hoặc chỉ chứa dấu cách."
        )
    if raw != raw.strip():
        raise PasswordValidationError(
            "Mật khẩu không được có dấu cách ở đầu hoặc cuối."
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise PasswordValidationError("Mật khẩu chứa ký tự điều khiển không hợp lệ.")
    if len(raw) < MIN_PASSWORD_LENGTH:
        raise PasswordValidationError(
            f"Mật khẩu cần ít nhất {MIN_PASSWORD_LENGTH} ký tự."
        )
    if len(raw) > MAX_PASSWORD_LENGTH:
        raise PasswordValidationError(f"Mật khẩu tối đa {MAX_PASSWORD_LENGTH} ký tự.")
    if len(set(raw)) == 1 or raw.lower() in COMMON_WEAK_PASSWORDS:
        raise PasswordValidationError("Mật khẩu quá phổ biến hoặc dễ đoán.")

    has_upper = any(ch.isupper() for ch in raw)
    has_lower = any(ch.islower() for ch in raw)
    has_digit = any(ch.isdigit() for ch in raw)
    if not (has_upper and has_lower and has_digit):
        raise PasswordValidationError(
            "Mật khẩu phải gồm ít nhất 1 chữ hoa, 1 chữ thường và 1 chữ số."
        )
    return raw


def normalize_full_name(raw: str | None, *, reject_blank: bool = False) -> str | None:
    """Trim a full_name string, enforce max length, and optionally reject blank strings."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("Họ và tên không hợp lệ.")
    cleaned = raw.strip()
    if not cleaned:
        if reject_blank:
            raise ValueError("Họ và tên không được chỉ chứa khoảng trắng.")
        return None
    if len(cleaned) > MAX_FULL_NAME_LENGTH:
        raise ValueError(f"Họ và tên tối đa {MAX_FULL_NAME_LENGTH} ký tự.")
    return cleaned
