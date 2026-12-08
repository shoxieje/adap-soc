"""Static catalog metadata injected into the assistant from the app layer."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple

LEGAL_REF = re.compile(
    r"(?<![\w/])[A-Z][A-Z0-9_]+/(?:C[IVXLCDM]+(?:/M\d+)?|"
    r"D\d+[a-z]?(?:/K\d+[a-z]?(?:/P(?:dd|[a-z]))?)?)(?![\w/])",
    re.IGNORECASE,
)


class LegalSource(NamedTuple):
    doc_id: str
    url: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class AssistantCatalog:
    rule_ids: tuple[str, ...]
    glossary_aliases: tuple[str, ...]
    glossary_names: Mapping[str, str]
    legal_documents: tuple[LegalSource, ...] = ()
