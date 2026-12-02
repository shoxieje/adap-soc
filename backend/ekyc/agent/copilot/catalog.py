"""Static catalog metadata injected into the copilot from the app layer."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple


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
