"""The legal texts the copilot cites: the checked-in corpus file, validated on load.

`data/manifests/legal-corpus-v1.json` is written offline by
`backend/scripts/legal/ingest_legal_texts.py` from the official PDFs and checked in; it sits
in `data/manifests/` because the image copies that folder (`backend/Dockerfile`), as it does
for `fx-v1.json`. It is the only copy: the tools read it (`tools_legal.corpus_library`).
"""

import re
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

CORPUS = (
    Path(__file__).resolve().parents[3] / "data" / "manifests" / "legal-corpus-v1.json"
)


class _Row(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CorpusDocument(_Row):
    doc_id: str = Field(max_length=32)
    doc_number: str
    title: str
    issuer: str
    issued: date
    effective_from: date
    status_note: str | None
    amended_by: str | None
    replaced: str | None
    url: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    retrieved_at: datetime
    articles_in_document: int = Field(ge=1)


class CorpusArticle(_Row):
    ref: str = Field(max_length=64)
    doc_id: str
    article: str
    clause: str | None
    point: str | None
    heading: str = Field(min_length=1)
    text: str = Field(min_length=1)
    version_label: str
    effective_from: date
    effective_to: date | None


class LegalCorpus(_Row):
    version: Literal[1]
    documents: list[CorpusDocument]
    articles: list[CorpusArticle]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        refs = [a.ref for a in self.articles]
        twice = sorted({r for r in refs if refs.count(r) > 1})
        if twice:
            raise ValueError(f"a ref is twice: {twice}")
        docs = {d.doc_id for d in self.documents}
        orphans = sorted({a.ref for a in self.articles if a.doc_id not in docs})
        if orphans:
            raise ValueError(f"rows of no document: {orphans}")
        return self


def cited_ref(doc_id: str, cited: str) -> str | None:
    """The ref of an article as a citation names it (`Điều 28`, `Điều 25 khoản 2`); None
    for a whole text ("") or a group of articles. Whether the library has it is the
    caller's to check."""
    found = re.fullmatch(r"Điều (\d+[a-z]?)(?: khoản (\d+))?", cited.strip())
    if found is None:
        return None
    return f"{doc_id}/D{found[1]}" + (f"/K{found[2]}" if found[2] else "")


@cache
def load_corpus(path: Path = CORPUS) -> LegalCorpus:
    return LegalCorpus.model_validate_json(path.read_text(encoding="utf-8"))
