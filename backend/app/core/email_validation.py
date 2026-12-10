"""Strict email normalization and domain validation.

Rejects malformed addresses, single-character domains (e.g. ``g.cam``), common
provider typos, disposable domains, and unrecognized TLDs while preserving RFC
2606 test domains (``example.com``, ``example.invalid``) for automated tests and
demo accounts. Optional live DNS/MX deliverability checking is available via
``check_deliverability=True`` (configured through ``settings.VERIFY_EMAIL_MX``).
"""

from __future__ import annotations

import email_validator

MAX_EMAIL_LENGTH = 255
MAX_LOCAL_LENGTH = 64

# RFC 2606 reserved domains allowed for automated tests and demo fixtures.
TEST_DOMAINS: frozenset[str] = frozenset(
    {
        "example.com",
        "example.org",
        "example.net",
    }
)

# Legitimate generic and country-code TLDs; intentionally excludes common typo
# TLDs such as .cam, .con, .cmo, .cm, .om, .vom.
ALLOWED_TLDS: frozenset[str] = frozenset(
    {
        # Generic TLDs
        "com",
        "org",
        "net",
        "edu",
        "gov",
        "mil",
        "int",
        "info",
        "biz",
        "name",
        "pro",
        "io",
        "co",
        "ai",
        "app",
        "dev",
        "me",
        "tech",
        "cloud",
        "xyz",
        "online",
        "site",
        "store",
        "bank",
        "finance",
        "asia",
        "global",
        "email",
        "digital",
        "solutions",
        "agency",
        "studio",
        "work",
        "id",
        "tv",
        "cc",
        "gg",
        "sh",
        "so",
        "to",
        "fm",
        # Country-code TLDs
        "vn",
        "us",
        "uk",
        "au",
        "ca",
        "de",
        "fr",
        "jp",
        "kr",
        "sg",
        "cn",
        "hk",
        "tw",
        "th",
        "my",
        "ph",
        "nl",
        "ch",
        "se",
        "no",
        "fi",
        "dk",
        "it",
        "es",
        "pt",
        "pl",
        "be",
        "at",
        "ie",
        "nz",
        "in",
        "br",
        "mx",
        "eu",
    }
)

SECOND_LEVEL_COUNTRY_LABELS: frozenset[str] = frozenset(
    {"com", "co", "edu", "gov", "org", "net", "ac", "ne", "or"}
)

TYPO_DOMAINS: frozenset[str] = frozenset(
    {
        "g.com",
        "g.cam",
        "gamil.com",
        "gmial.com",
        "gmal.com",
        "gmali.com",
        "gmaill.com",
        "gnail.com",
        "gmail.co",
        "gmail.cm",
        "gmail.con",
        "gmail.om",
        "gmail.cmo",
        "gmail.vom",
        "gmail.vn",
        "googlemail.co",
        "yaho.com",
        "yahooo.com",
        "yhoo.com",
        "yahoo.con",
        "yahoo.co",
        "outlok.com",
        "outllok.com",
        "outlook.con",
        "hotmial.com",
        "hotmal.com",
        "hotmail.con",
        "iclod.com",
        "icoud.com",
        "icloud.con",
    }
)

DISPOSABLE_DOMAINS: frozenset[str] = frozenset(
    {
        "mailinator.com",
        "guerrillamail.com",
        "tempmail.com",
        "10minutemail.com",
        "yopmail.com",
        "trashmail.com",
        "fakeinbox.com",
        "sharklasers.com",
    }
)


class EmailValidationError(ValueError):
    """Raised when an email address fails syntax, domain, or deliverability checks."""


def _registrable_label(labels: list[str]) -> str:
    if (
        len(labels) >= 3
        and len(labels[-1]) == 2
        and labels[-2] in SECOND_LEVEL_COUNTRY_LABELS
    ):
        return labels[-3]
    return labels[-2]


def validate_email_address(raw: str, *, check_deliverability: bool = False) -> str:
    """Normalize and strictly validate an email address.

    Returns the normalized lowercase address or raises ``EmailValidationError``.
    """
    if not isinstance(raw, str):
        raise EmailValidationError("Email không hợp lệ.")

    candidate = raw.strip()
    if not candidate or len(candidate) > MAX_EMAIL_LENGTH:
        raise EmailValidationError("Email không hợp lệ hoặc quá dài.")

    try:
        info = email_validator.validate_email(
            candidate,
            check_deliverability=False,
            test_environment=True,
        )
    except email_validator.EmailNotValidError as exc:
        raise EmailValidationError("Định dạng email không hợp lệ.") from exc

    local = info.local_part.lower()
    domain = info.domain.lower()
    normalized = f"{local}@{domain}"

    if len(local) > MAX_LOCAL_LENGTH or len(normalized) > MAX_EMAIL_LENGTH:
        raise EmailValidationError("Email quá dài.")

    if domain in TEST_DOMAINS:
        return normalized

    if domain in TYPO_DOMAINS:
        raise EmailValidationError(
            "Tên miền email có thể bị gõ nhầm. Vui lòng kiểm tra lại."
        )

    if domain in DISPOSABLE_DOMAINS:
        raise EmailValidationError("Không hỗ trợ địa chỉ email tạm thời.")

    labels = domain.split(".")
    if len(labels) < 2:
        raise EmailValidationError("Tên miền email không hợp lệ.")

    tld = labels[-1]
    if tld not in ALLOWED_TLDS:
        raise EmailValidationError("Đuôi tên miền email không hợp lệ.")

    if len(_registrable_label(labels)) < 2:
        raise EmailValidationError("Tên miền email không hợp lệ.")

    if check_deliverability:
        try:
            email_validator.validate_email(
                normalized,
                check_deliverability=True,
            )
        except email_validator.EmailNotValidError as exc:
            raise EmailValidationError(
                "Tên miền email không tồn tại hoặc không thể nhận thư."
            ) from exc

    return normalized
