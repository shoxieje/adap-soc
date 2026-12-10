import hashlib
import hmac
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import emails
import jwt
from jinja2 import Environment, FileSystemLoader, select_autoescape
from jwt.exceptions import InvalidTokenError

from app.core import security
from app.core.config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_EMAIL_ENV = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "email-templates"),
    autoescape=select_autoescape(["html", "xml"]),
)


@dataclass
class EmailData:
    html_content: str
    subject: str


def _sanitize_subject(subject: str) -> str:
    return subject.replace("\r", " ").replace("\n", " ").strip()


def render_email_template(*, template_name: str, context: dict[str, Any]) -> str:
    template = _EMAIL_ENV.get_template(template_name)
    html_content = template.render(context)
    return html_content


def send_email(
    *,
    email_to: str,
    subject: str = "",
    html_content: str = "",
) -> None:
    assert settings.emails_enabled, "no provided configuration for email variables"
    assert settings.EMAILS_FROM_EMAIL  # For type checker
    message = emails.message.Message(
        subject=_sanitize_subject(subject),
        html=html_content,
        mail_from=(settings.EMAILS_FROM_NAME, settings.EMAILS_FROM_EMAIL),
    )
    smtp_options = {"host": settings.SMTP_HOST, "port": settings.SMTP_PORT}
    if settings.SMTP_TLS:
        smtp_options["tls"] = True
    elif settings.SMTP_SSL:
        smtp_options["ssl"] = True
    if settings.SMTP_USER:
        smtp_options["user"] = settings.SMTP_USER
    if settings.SMTP_PASSWORD:
        smtp_options["password"] = settings.SMTP_PASSWORD
    response = message.send(to=email_to, smtp=smtp_options)
    logger.info(f"send email result: {response}")


def generate_test_email(email_to: str) -> EmailData:
    project_name = settings.PROJECT_NAME
    subject = f"{project_name} - Test email"
    html_content = render_email_template(
        template_name="test_email.html",
        context={"project_name": settings.PROJECT_NAME, "email": email_to},
    )
    return EmailData(html_content=html_content, subject=subject)


def generate_reset_password_email(email_to: str, email: str, token: str) -> EmailData:
    project_name = settings.PROJECT_NAME
    subject = f"{project_name} - Password recovery for user {email}"
    link = f"{settings.FRONTEND_HOST}/reset-password?token={token}"
    html_content = render_email_template(
        template_name="reset_password.html",
        context={
            "project_name": settings.PROJECT_NAME,
            "username": email,
            "email": email_to,
            "valid_hours": settings.EMAIL_RESET_TOKEN_EXPIRE_HOURS,
            "link": link,
        },
    )
    return EmailData(html_content=html_content, subject=subject)


def generate_new_account_email(
    email_to: str, username: str, setup_token: str
) -> EmailData:
    project_name = settings.PROJECT_NAME
    subject = _sanitize_subject(f"{project_name} - New account for user {username}")
    link = f"{settings.FRONTEND_HOST}/reset-password?token={setup_token}"
    html_content = render_email_template(
        template_name="new_account.html",
        context={
            "project_name": settings.PROJECT_NAME,
            "username": username,
            "email": email_to,
            "valid_hours": settings.EMAIL_RESET_TOKEN_EXPIRE_HOURS,
            "link": link,
        },
    )
    return EmailData(html_content=html_content, subject=subject)


PASSWORD_RESET_PURPOSE = "password_reset"


@dataclass(frozen=True)
class PasswordResetClaims:
    email: str
    password_fingerprint: str


def _password_fingerprint(hashed_password: str) -> str:
    """Keyed digest of the current password hash so any password change revokes old tokens."""
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        hashed_password.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]


def generate_password_reset_token(email: str, *, hashed_password: str) -> str:
    delta = timedelta(hours=settings.EMAIL_RESET_TOKEN_EXPIRE_HOURS)
    now = datetime.now(UTC)
    expires = now + delta
    exp = expires.timestamp()
    encoded_jwt = jwt.encode(
        {
            "exp": exp,
            "nbf": now,
            "sub": email.strip().lower(),
            "purpose": PASSWORD_RESET_PURPOSE,
            "pwh": _password_fingerprint(hashed_password),
        },
        settings.SECRET_KEY,
        algorithm=security.ALGORITHM,
    )
    return encoded_jwt


def verify_password_reset_token(token: str) -> PasswordResetClaims | None:
    try:
        decoded_token = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[security.ALGORITHM]
        )
    except InvalidTokenError:
        return None
    if decoded_token.get("purpose") != PASSWORD_RESET_PURPOSE:
        return None
    sub = decoded_token.get("sub")
    pwh = decoded_token.get("pwh")
    if not isinstance(sub, str) or not sub or not isinstance(pwh, str) or not pwh:
        return None
    return PasswordResetClaims(email=sub, password_fingerprint=pwh)


def verify_password_reset_token_for_user(
    token: str, *, email: str, hashed_password: str
) -> bool:
    claims = verify_password_reset_token(token)
    if claims is None:
        return False
    if claims.email != email.strip().lower():
        return False
    return hmac.compare_digest(
        claims.password_fingerprint, _password_fingerprint(hashed_password)
    )
