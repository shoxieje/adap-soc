from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.models import PasswordRecoveryRequest
from app.utils import (
    generate_new_account_email,
    generate_password_reset_token,
    render_email_template,
)


def test_render_email_template_escapes_html_injection() -> None:
    payload = '<img src=x onerror="alert(1)"><script>evil()</script>'
    html = render_email_template(
        template_name="reset_password.html",
        context={
            "project_name": "Agentic eKYC",
            "username": payload,
            "email": "user@gmail.com",
            "valid_hours": 48,
            "link": "https://example.com/reset-password?token=abc",
        },
    )
    assert "<script>evil()</script>" not in html
    assert '<img src=x onerror="alert(1)">' not in html
    assert "&lt;script&gt;evil()&lt;/script&gt;" in html


def test_new_account_email_sends_setup_link_without_plaintext_password() -> None:
    setup_token = generate_password_reset_token(
        email="staff@gmail.com", hashed_password="$argon2id$fakehash"
    )
    email_data = generate_new_account_email(
        email_to="staff@gmail.com",
        username="staff@gmail.com",
        setup_token=setup_token,
    )
    assert f"/reset-password?token={setup_token}" in email_data.html_content
    assert "Password</span>" not in email_data.html_content
    assert "staff@gmail.com" in email_data.html_content


def test_password_recovery_request_checks_syntax_only() -> None:
    # an existing account recovers whatever its domain; the lookup is case-insensitive
    assert PasswordRecoveryRequest(email="review@example.museum").email
    assert PasswordRecoveryRequest(email="aaaaaaaaaaa@g.cam").email

    with pytest.raises(ValidationError):
        PasswordRecoveryRequest(email="not-an-email")

    with pytest.raises(ValidationError):
        PasswordRecoveryRequest.model_validate(
            {"email": "user@gmail.com", "extra": "nope"}
        )
