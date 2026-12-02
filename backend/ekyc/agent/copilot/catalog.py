"""Static catalog metadata injected into the copilot from the app layer."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple

LEGAL_REF = re.compile(
    r"\b[A-Z][A-Z0-9_]+/D\d+[a-z]?(?:/K\d+(?:/P(?:dd|[a-z]))?)?\b",
    re.IGNORECASE,
)


class LegalSource(NamedTuple):
    doc_id: str
    url: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class CopilotCatalog:
    rule_ids: tuple[str, ...]
    glossary_aliases: tuple[str, ...]
    glossary_names: Mapping[str, str]
    legal_documents: tuple[LegalSource, ...] = ()
