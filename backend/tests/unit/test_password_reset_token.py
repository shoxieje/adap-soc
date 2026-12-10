from __future__ import annotations

from datetime import timedelta

import jwt

from app.core.security import create_access_token, get_password_hash
from app.utils import (
    generate_password_reset_token,
    verify_password_reset_token,
    verify_password_reset_token_for_user,
)


def test_reset_token_valid_before_password_change_and_invalid_after() -> None:
    email = "user@gmail.com"
    old_hash = get_password_hash("OldPassword123")
    token = generate_password_reset_token(email=email, hashed_password=old_hash)

    claims = verify_password_reset_token(token)
    assert claims is not None
    assert claims.email == email
    assert verify_password_reset_token_for_user(
        token, email=email, hashed_password=old_hash
    )

    # Even re-hashing the same password creates a fresh Argon2 salt, invalidating the token.
    new_hash = get_password_hash("OldPassword123")
    assert new_hash != old_hash
    assert not verify_password_reset_token_for_user(
        token, email=email, hashed_password=new_hash
    )


def test_reset_token_payload_does_not_leak_raw_password_hash() -> None:
    old_hash = get_password_hash("SecretPass999")
    token = generate_password_reset_token(
        email="user@gmail.com", hashed_password=old_hash
    )
    unverified = jwt.decode(token, options={"verify_signature": False})
    assert old_hash not in str(unverified)
    assert unverified["purpose"] == "password_reset"


def test_access_token_cannot_be_used_as_password_reset_token() -> None:
    access = create_access_token("user@gmail.com", timedelta(minutes=10))
    assert verify_password_reset_token(access) is None


def test_reset_token_rejects_wrong_email_or_invalid_token() -> None:
    old_hash = get_password_hash("SecretPass999")
    token = generate_password_reset_token(
        email="victim@gmail.com", hashed_password=old_hash
    )
    assert not verify_password_reset_token_for_user(
        token, email="other@gmail.com", hashed_password=old_hash
    )
    assert verify_password_reset_token("not-a-jwt") is None
