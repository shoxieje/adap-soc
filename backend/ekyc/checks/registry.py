"""Onboarding checks #1-#10 and #13 in default order (architecture §3, fallback B3).

An owner replaces a stub by rebinding the name in its subpackage (e.g. `FACE_MATCH = ArcFaceCheck(...)`
in `ekyc/checks/person/__init__.py`). The check name and number stay the same.
"""

from collections.abc import Mapping
from types import MappingProxyType

from ekyc.checks.attempts import ATTEMPT_PATTERN
from ekyc.checks.base import Check
from ekyc.checks.blacklist import BLACKLIST
from ekyc.checks.document import (
    CAPTURE_QUALITY,
    CCCD_RULES,
    DOCUMENT_TYPE,
    FORGERY,
    OCR,
    QUALITY_GATE,
)
from ekyc.checks.person import DEEPFAKE, DUPLICATE_FACE, FACE_MATCH, LIVENESS

_ORDER: tuple[Check, ...] = (
    CAPTURE_QUALITY,
    DOCUMENT_TYPE,
    QUALITY_GATE,
    OCR,
    CCCD_RULES,
    FORGERY,
    BLACKLIST,
    FACE_MATCH,
    LIVENESS,
    DEEPFAKE,
    DUPLICATE_FACE,
    ATTEMPT_PATTERN,
)

ONBOARDING_CHECKS: Mapping[str, Check] = MappingProxyType({c.name: c for c in _ORDER})
