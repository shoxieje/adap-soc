"""Shared PII detectors: values in text and sensitive field names in structured inputs.

Used by `ekyc.agent.llm` (the input firewall on every LLM call) and `ekyc.agent.assistant`
(input/output checks and turn persistence redaction). Account IDs masked to their last 3
characters (`•••••••••441`, per `MASK_ACCOUNT_IDS`) are allowed; unmasked `<bank>/<account>`
IDs are flagged.
"""

import re
import unicodedata
from collections.abc import Iterator, Mapping

SENSITIVE_INPUT_FIELDS = frozenset(
    {
        "account_holder_name",
        "address",
        "api_key",
        "back_img",
        "cccd",
        "customer_name",
        "date_of_birth",
        "dob",
        "email",
        "face_image",
        "front_image",
        "front_img",
        "full_name",
        "ground_truth",
        "hashed_password",
        "holder_name",
        "id_number",
        "image",
        "images",
        "is_laundering",
        "national_id",
        "ocr_text",
        "passport",
        "passport_number",
        "password",
        "phone",
        "phone_number",
        "place_of_origin",
        "place_of_residence",
        "portrait",
        "portrait_img",
        "private_key",
        "raw_image",
    }
)

_PII_FIELD = re.compile(
    r"\b(?:is[_ -]laundering|ground[_ -]truth|full[_ -]name|"
    r"(?:customer|holder|account_holder)[_ -]name|"
    r"email|phone(?:[_ -]number)?|password|hashed_password|cccd|national[_ -]id|"
    r"passport(?:[_ -]number)?|address|date[_ -]of[_ -]birth|dob|"
    r"face[_ -]image|portrait|private[_ -]key|api[_ -]key)\b",
    flags=re.IGNORECASE,
)

_DOCUMENT_REFERENCE = re.compile(
    r'https?://[^\s<>()\[\]{}"`]+|'
    r"\b[\w-]+(?:\.[a-z][a-z0-9]{0,9})+\b|"
    r"\b(?:[a-z][\w-]*_\d{4}(?:/[a-z][\w-]*)+|\d{1,4}/\d{4}/[a-zđ][\w-]*)\b",
    flags=re.IGNORECASE,
)

_VALUE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email", re.compile(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", flags=re.IGNORECASE)),
    (
        "account_id",
        re.compile(
            r"(?<![\w.])\d{1,6}/(?=[0-9A-Fa-f]{7,}(?!\w))(?=[0-9A-Fa-f]*\d)[0-9A-Fa-f]{7,}(?!\w)"
        ),
    ),
    (
        "passport",
        re.compile(
            r"(?<![A-Za-z0-9_/-])[A-Za-z]{1,2}\d{7,8}(?![A-Za-z0-9_-])",
        ),
    ),
    (
        "phone",
        re.compile(
            r"(?<!\w)(?:\+?84[ .-]?|0)(?:\d[ .-]?){8,9}\d(?!\w)|"
            r"(?<!\w)\+[1-9]\d{0,2}[ .-](?:\d[ .-]?){7,10}\d(?!\w)"
        ),
    ),
    (
        "image",
        re.compile(
            r"data:image/|https?://\S*(?:\.png|\.jpe?g|\.webp|\.gif)\b",
            flags=re.IGNORECASE,
        ),
    ),
    ("secret", re.compile(r"(?<![\w-])AIza[A-Za-z0-9_-]{34,}(?![\w-])")),
)


_NATIONAL_ID_NUMBER = re.compile(
    r"(?<![\w.,])(?:[0-9][ -]?){8}[0-9](?:[ -]?[0-9][ -]?[0-9][ -]?[0-9])?(?!\w|[.,]\d|[ -]\d)"
)
_ID_CUE = r"(?:cccd|cmnd(?: cu)?|can cuoc(?: cong dan)?|(?:national )?id|so dinh danh)"
_ID_PREFIX = re.compile(rf"""\b{_ID_CUE}\b(?:\s+[a-z]+){{0,4}}[\s:#(="'*_`]*$""")
_ID_SUFFIX = re.compile(rf"""^[\s)"'*_`]*(?:[a-z]+\s+){{0,4}}{_ID_CUE}\b""")
_AMOUNT_UNIT = re.compile(r"^[\s*_`]*(?:dong|vnd|usd|trieu|ty|million|billion)\b")


def _has_national_id(text: str) -> bool:
    # Fold accents and preserve the separators between the cue and the value.
    text = unicodedata.normalize("NFKD", _DOCUMENT_REFERENCE.sub(" ", text.lower()))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).replace("đ", "d")
    return any(
        not _AMOUNT_UNIT.match(text[match.end() :])
        and (
            _ID_PREFIX.search(text[: match.start()])
            or _ID_SUFFIX.match(text[match.end() :])
        )
        for match in _NATIONAL_ID_NUMBER.finditer(text)
    )


def _strip_format_chars(text: str) -> str:
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def _value_kinds(cleaned: str) -> Iterator[str]:
    for kind, pattern in _VALUE_PATTERNS:
        if pattern.search(cleaned):
            yield kind
    if _has_national_id(cleaned):
        yield "national_id"


def find_pii(text: str) -> list[str]:
    """Return the kinds of PII values or sensitive field names detected in `text`."""
    cleaned = unicodedata.normalize("NFC", _strip_format_chars(text))
    kinds = list(_value_kinds(cleaned))
    if _PII_FIELD.search(cleaned):
        kinds.append("sensitive_field")
    return kinds


def contains_pii(text: str) -> bool:
    """True when `text` contains a sensitive value or field name."""
    return bool(find_pii(text))


def contains_pii_value(text: str) -> bool:
    """True when `text` contains a sensitive value."""
    return any(_value_kinds(_strip_format_chars(text)))


def contains_sensitive_field(value: object) -> bool:
    """True when any nested mapping key in `value` is in `SENSITIVE_INPUT_FIELDS`."""
    if isinstance(value, Mapping):
        return any(
            str(key).lower() in SENSITIVE_INPUT_FIELDS or contains_sensitive_field(item)
            for key, item in value.items()
        )
    if isinstance(value, list | tuple):
        return any(contains_sensitive_field(item) for item in value)
    return False
