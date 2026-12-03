"""Load the checked-in, page-linked corpus and validate its preorder tree."""

import re
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ekyc.contracts.chatbot import LegalDocumentOut, LegalKind, LegalNode, LegalRefOut

CORPUS = (
    Path(__file__).resolve().parents[3] / "data" / "manifests" / "legal-corpus-v1.json"
)
POINTS = "abcdđeghiklmnopqrstuvxy"
PARENTS: dict[LegalKind, tuple[LegalKind, ...]] = {
    "document": (),
    "chapter": ("document",),
    "section": ("chapter",),
    "article": ("document", "chapter", "section"),
    "clause": ("article",),
    "point": ("clause",),
}
LABELS = {
    "chapter": ("Chương", "C", r"[IVXLCDM]+"),
    "section": ("Mục", "M", r"\d+"),
    "article": ("Điều", "D", r"\d+[a-z]?"),
    "clause": ("Khoản", "K", r"\d+[a-z]?"),
    "point": ("Điểm", "P", f"[{POINTS}]"),
}


def _order(kind: LegalKind, label: str) -> tuple[int, str]:
    if kind == "chapter":
        roman = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
        values = [roman[char] for char in label]
        return sum(
            -n if n < after else n
            for n, after in zip(values, [*values[1:], 0], strict=True)
        ), ""
    if kind == "point":
        return POINTS.index(label) + 1, ""
    number = re.fullmatch(r"(\d+)([a-z]?)", label)
    assert number is not None
    return int(number[1]), number[2]


class CorpusDocument(LegalDocumentOut):
    # The reader and list tool derive these from the validated nodes.
    article_refs: list[str] = Field(default_factory=list, exclude=True)
    version_label: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    retrieved_at: datetime


class LegalCorpus(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal[1]
    documents: list[CorpusDocument]
    nodes: list[LegalNode]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        docs = {doc.doc_id: doc for doc in self.documents}
        if len(docs) != len(self.documents):
            raise ValueError("duplicate document")
        roots: list[str] = []
        nodes: dict[str, LegalNode] = {}
        active: list[str] = []
        pages: dict[str, int] = {}
        sibling_order: dict[tuple[str, LegalKind], tuple[int, str]] = {}
        article_numbers: dict[str, list[tuple[int, str]]] = {key: [] for key in docs}

        for node in self.nodes:
            if node.ref in nodes:
                raise ValueError(f"duplicate ref: {node.ref}")
            if node.doc_id not in docs:
                raise ValueError(f"unknown document: {node.doc_id}")
            doc = docs[node.doc_id]
            if node.source_url != f"{doc.url}#page={node.source_page}":
                raise ValueError(f"wrong source URL: {node.ref}")
            previous_page = pages.get(node.doc_id, 1)
            if node.source_page < previous_page:
                raise ValueError(f"node out of page order: {node.ref}")
            pages[node.doc_id] = node.source_page
            if node.kind == "document":
                if (
                    node.parent is not None
                    or node.ref != doc.doc_id
                    or node.label != doc.title
                    or node.path != node.label
                    or node.source_page != 1
                ):
                    raise ValueError(f"invalid root: {node.ref}")
                roots.append(node.ref)
                active.clear()
            else:
                if node.parent is None or node.parent not in active:
                    raise ValueError(f"parent missing or out of order: {node.ref}")
                parent = nodes[node.parent]
                if (
                    parent.kind not in PARENTS[node.kind]
                    or parent.doc_id != node.doc_id
                ):
                    raise ValueError(f"invalid parent: {node.ref}")
                active = active[: active.index(parent.ref) + 1]
                label, prefix, pattern = LABELS[node.kind]
                match = re.fullmatch(rf"{label} ({pattern})", node.label)
                if match is None:
                    raise ValueError(f"invalid label: {node.ref}")
                suffix = "dd" if match[1] == "đ" else match[1]
                base = doc.doc_id if node.kind == "article" else parent.ref
                if (
                    node.ref != f"{base}/{prefix}{suffix}"
                    or node.path != f"{parent.path} › {node.label}"
                ):
                    raise ValueError(f"invalid ref or path: {node.ref}")
                position = _order(node.kind, match[1])
                key = (doc.doc_id if node.kind == "article" else parent.ref, node.kind)
                previous = sibling_order.get(key, (0, ""))
                next_letter = chr(ord(previous[1] or "`") + 1)
                if position not in {(previous[0] + 1, ""), (previous[0], next_letter)}:
                    raise ValueError(f"node out of provision order: {node.ref}")
                sibling_order[key] = position
                if node.kind == "article":
                    article_numbers[doc.doc_id].append(position)
            nodes[node.ref] = node
            active.append(node.ref)

        if roots != list(docs):
            raise ValueError("document roots missing or out of order")
        for doc_id, numbers in article_numbers.items():
            if len(numbers) != docs[doc_id].articles_in_document:
                raise ValueError(f"articles missing: {doc_id}")
        return self


@cache
def load_corpus(path: Path = CORPUS) -> LegalCorpus:
    return LegalCorpus.model_validate_json(path.read_bytes())


@cache
def legal_ref(ref: str) -> LegalRefOut:
    """Resolve a catalog link. A dangling catalog ref is an error."""
    corpus = load_corpus()
    node = next((node for node in corpus.nodes if node.ref == ref), None)
    if node is None:
        raise ValueError(f"unknown legal ref: {ref}")
    doc = next(doc for doc in corpus.documents if doc.doc_id == node.doc_id)
    return LegalRefOut(
        ref=ref,
        doc_id=doc.doc_id,
        doc_number=doc.doc_number,
        title=doc.title,
        path=node.path,
        source_url=node.source_url,
        effective_from=node.effective_from,
    )
