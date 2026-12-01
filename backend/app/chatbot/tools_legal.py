"""Module 2C: the legal texts the copilot cites, word for word, from the database.

`get_legal_article`, `search_legal_articles` and `list_legal_documents` only read
`legal_document` and `legal_article` (seeded from the official texts, `legal_corpus.py`). A
tool reads the whole library once per call (some 120 rows) and a pure function answers, so
the same call on the same rows gives the same answer.

**Get.** A `ref` gives its row word for word, its document and validity, and the refs of the
clauses or points right under it. An unknown ref is `not_found` with `suggested_refs`: the
same ref in other letter case, then its nearest existing parent (`.../D28/K20` → `.../D28`),
then the nearest refs by spelling (`difflib`), three at most.

**Search** is deterministic, on text folded as the glossary folds it (case and diacritics
dropped, `đ` as `d`), in three tiers, each in a fixed order:
1. `glossary`: a glossary term whose name or alias is the query, holds it, or is held in it
   (whole words) and cites an article the library has: "chia nhỏ" gives the three clauses
   "Chia nhỏ giao dịch" cites, D28/K2, D29/K3 and D33a/K1, in that order;
2. `phrase`: the rows holding the whole query (an article's heading counts for the article);
3. `all_words`: only when the two above find nothing, the rows holding every word.
A row is left out when one of its clauses or points also matched (the most specific wins).
Nothing found is `not_found`, with the articles whose heading shares the most words with
the query when there are any.
"""

import difflib
import re
import time
from collections.abc import Iterable
from datetime import date
from functools import cache
from typing import Any, Final, Literal, NamedTuple

from sqlmodel import Session, select

from app.chatbot import glossary_texts
from app.chatbot._common import ToolInputError, elapsed_ms, refusal
from app.chatbot.legal_corpus import cited_ref, load_corpus
from app.chatbot.tools_knowledge import fold
from app.models import LegalArticle, LegalDocument
from ekyc.contracts.chatbot import (
    LEGAL_SEARCH_LIMIT_DEFAULT,
    LEGAL_SEARCH_LIMIT_MAX,
    LegalArticleData,
    LegalDocumentOut,
    LegalHit,
    ListLegalData,
    SearchLegalData,
    ToolMeta,
    ToolResponse,
)

SOURCE: Final = "postgres:legal_document,legal_article"
QUERY_MAX: Final = 200
SUGGESTIONS: Final = 3
POINT_ORDER: Final = "abcdđeghiklmnopqrstuvxy"


class Doc(NamedTuple):
    doc_id: str
    doc_number: str
    title: str
    issuer: str
    issued: date
    effective_from: date
    status_note: str | None
    amended_by: str | None
    replaced: str | None
    url: str


class Row(NamedTuple):
    ref: str
    doc_id: str
    article: str
    clause: str | None
    point: str | None
    heading: str
    text: str
    version_label: str
    effective_from: date
    effective_to: date | None


class Library(NamedTuple):
    documents: tuple[Doc, ...]  # oldest first
    rows: tuple[Row, ...]  # each document's rows in its own order


def _library(docs: Iterable[Doc], rows: Iterable[Row]) -> Library:
    ordered = tuple(sorted(docs, key=lambda d: (d.issued, d.doc_id)))
    place = {d.doc_id: i for i, d in enumerate(ordered)}

    def key(r: Row) -> tuple[int, int, str, int, int]:
        found = re.fullmatch(r"(\d+)([a-z]?)", r.article)
        return (
            place[r.doc_id],
            int(found[1]) if found else 0,
            found[2] if found else r.article,
            -1 if r.clause is None else int(r.clause),
            -1 if r.point is None else POINT_ORDER.index(r.point),
        )

    return Library(ordered, tuple(sorted(rows, key=key)))


def read_library(session: Session) -> Library:
    docs = session.exec(select(LegalDocument)).all()
    rows = session.exec(select(LegalArticle)).all()
    return _library(
        (Doc(**d.model_dump(include=set(Doc._fields))) for d in docs),
        (Row(**r.model_dump(include=set(Row._fields))) for r in rows),
    )


@cache
def corpus_library() -> Library:
    """The library as the checked-in corpus has it: what the seed puts in the database."""
    corpus = load_corpus()
    return _library(
        (Doc(**d.model_dump(include=set(Doc._fields))) for d in corpus.documents),
        (Row(**r.model_dump(include=set(Row._fields))) for r in corpus.articles),
    )


def _parent(ref: str) -> str | None:
    head, _, last = ref.rpartition("/")
    return head if last[:1] in {"K", "P"} else None


def _suggest(lib: Library, ref: str) -> list[str] | None:
    refs = [r.ref for r in lib.rows]
    found = [r for r in refs if r.casefold() == ref.casefold()]
    parts = ref.split("/")
    for i in range(len(parts) - 1, 1, -1):
        if (parent := "/".join(parts[:i])) in refs:
            found.append(parent)
    found += difflib.get_close_matches(ref, refs, n=SUGGESTIONS, cutoff=0.6)
    unique = list(dict.fromkeys(found))[:SUGGESTIONS]
    return unique or None


def _not_found(message: str, suggested: list[str] | None) -> ToolResponse:
    answer = refusal("not_found", message, source=SOURCE)
    if suggested:
        answer = answer.model_copy(
            update={"data": {**answer.data, "suggested_refs": suggested}}
        )
    return answer


def article(lib: Library, ref: object) -> ToolResponse:
    """One row word for word, or `not_found` with the nearest refs."""
    if not isinstance(ref, str) or not ref.strip():
        return refusal("error", "ref không được để trống.", source=SOURCE)
    ref = ref.strip()
    rows = {r.ref: r for r in lib.rows}
    row = rows.get(ref)
    if row is None:
        return _not_found(
            f"Không có điều khoản {ref!r} trong CSDL luật.", _suggest(lib, ref)
        )
    doc = next(d for d in lib.documents if d.doc_id == row.doc_id)
    data = LegalArticleData(
        ref=row.ref,
        doc_id=row.doc_id,
        doc_number=doc.doc_number,
        document_title=doc.title,
        article=row.article,
        clause=row.clause,
        point=row.point,
        heading=row.heading,
        text=row.text,
        url=doc.url,
        version_label=row.version_label,
        effective_from=row.effective_from,
        effective_to=row.effective_to,
        parts=[r.ref for r in lib.rows if _parent(r.ref) == row.ref],
    )
    return ToolResponse(
        status="ok", data=data.model_dump(mode="json"), meta=ToolMeta(source=SOURCE)
    )


def _query(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ToolInputError("query không được để trống.")
    if len(value) > QUERY_MAX:
        raise ToolInputError(f"query dài quá {QUERY_MAX} ký tự.")
    return value.strip()


def _limit(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolInputError(f"limit phải là số nguyên: {value!r}.")
    if not 1 <= value <= LEGAL_SEARCH_LIMIT_MAX:
        raise ToolInputError(f"limit phải từ 1 đến {LEGAL_SEARCH_LIMIT_MAX}: {value}.")
    return value


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", fold(text))


def _hay(row: Row) -> str:
    return fold(row.text if row.clause else f"{row.heading} {row.text}")


def _specific(rows: list[Row]) -> list[Row]:
    """`rows` without a row one of whose clauses or points is also in it."""
    refs = {r.ref for r in rows}
    return [r for r in rows if not any(x.startswith(f"{r.ref}/") for x in refs)]


def _glossary_hits(
    lib: Library, scope: dict[str, Row], q: str
) -> list[tuple[Row, str]]:
    ids = {d.doc_number: d.doc_id for d in lib.documents}
    padded = f" {q} "
    hits = []
    for term in glossary_texts.LEGAL_TERMS:
        names = [f" {fold(n)} " for n in (term["term"], *term["aliases"])]
        if not any(padded in n or n in padded for n in names):
            continue
        for key, cited in term["legal"]:
            doc_id = ids.get(glossary_texts.LEGAL_REFS[key]["doc_number"])
            ref = None if doc_id is None else cited_ref(doc_id, cited)
            if ref in scope:
                hits.append((scope[ref], term["term_id"]))
    return hits


def search(lib: Library, query: object, doc_id: object, limit: object) -> ToolResponse:
    """The rows matching `query`, in three tiers (see the module), at most `limit`."""
    doc_ids = sorted(d.doc_id for d in lib.documents)
    try:
        text = _query(query)
        if doc_id is not None and doc_id not in doc_ids:
            raise ToolInputError(f"doc_id không hợp lệ: {doc_id!r}.", doc_ids)
        top = _limit(limit)
    except ToolInputError as bad:
        return bad.response(SOURCE)
    q = fold(text)
    scope = {r.ref: r for r in lib.rows if doc_id is None or r.doc_id == doc_id}
    tiers: list[tuple[Literal["glossary", "phrase", "all_words"], Row, str | None]] = [
        ("glossary", row, term) for row, term in _glossary_hits(lib, scope, q)
    ]
    tiers += [
        ("phrase", row, None)
        for row in _specific([r for r in scope.values() if q in _hay(r)])
    ]
    if not tiers:
        words = set(_words(text))
        tiers += [
            ("all_words", row, None)
            for row in _specific(
                [r for r in scope.values() if words <= set(re.findall(r"\w+", _hay(r)))]
            )
        ]
    seen: dict[str, LegalHit] = {}
    numbers = {d.doc_id: d.doc_number for d in lib.documents}
    for how, row, term in tiers:
        seen.setdefault(
            row.ref,
            LegalHit(
                ref=row.ref,
                doc_id=row.doc_id,
                doc_number=numbers[row.doc_id],
                heading=row.heading,
                text=row.text,
                effective_from=row.effective_from,
                matched_by=how,
                glossary_term_id=term,
            ),
        )
    if not seen:
        return _not_found(
            f"Không có điều khoản nào khớp {text!r}.", _by_heading(scope.values(), text)
        )
    hits = list(seen.values())
    data = SearchLegalData(
        query=text,
        doc_id=doc_id if isinstance(doc_id, str) else None,
        total_matches=len(hits),
        results=hits[:top],
    )
    return ToolResponse(
        status="ok", data=data.model_dump(mode="json"), meta=ToolMeta(source=SOURCE)
    )


def _by_heading(rows: Iterable[Row], query: str) -> list[str] | None:
    """The articles whose heading shares the most words with `query` (at least one)."""
    asked = set(_words(query))
    scored = [
        (len(asked & set(_words(r.heading))), r.ref) for r in rows if r.clause is None
    ]
    best = max((n for n, _ in scored), default=0)
    if best == 0:
        return None
    return [ref for n, ref in scored if n == best][:SUGGESTIONS]


def documents(lib: Library) -> ToolResponse:
    """Every document, oldest first, with the articles the library has of it."""
    data = ListLegalData(
        count=len(lib.documents),
        documents=[
            LegalDocumentOut(
                **d._asdict(),
                article_refs=[
                    r.ref for r in lib.rows if r.doc_id == d.doc_id and r.clause is None
                ],
            )
            for d in lib.documents
        ],
    )
    return ToolResponse(
        status="ok", data=data.model_dump(mode="json"), meta=ToolMeta(source=SOURCE)
    )


# ---- the tools --------------------------------------------------------------------------


def get_legal_article(session: Session, ref: object) -> dict[str, Any]:
    """One article, clause or point of a legal text, word for word (2C)."""
    started = time.perf_counter()
    return (
        article(read_library(session), ref).with_latency(elapsed_ms(started)).as_dict()
    )


def search_legal_articles(
    session: Session,
    query: object,
    doc_id: object = None,
    limit: object = LEGAL_SEARCH_LIMIT_DEFAULT,
) -> dict[str, Any]:
    """The articles, clauses or points matching `query` (2C)."""
    started = time.perf_counter()
    try:  # what can be refused without the library is refused before reading it
        _query(query)
        _limit(limit)
    except ToolInputError as bad:
        answer = bad.response(SOURCE)
    else:
        answer = search(read_library(session), query, doc_id, limit)
    return answer.with_latency(elapsed_ms(started)).as_dict()


def list_legal_documents(session: Session) -> dict[str, Any]:
    """The legal texts the library holds (2C)."""
    started = time.perf_counter()
    return documents(read_library(session)).with_latency(elapsed_ms(started)).as_dict()
