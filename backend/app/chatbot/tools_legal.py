"""Read the page-linked legal corpus. All lookups and lexical scores are deterministic."""

import difflib
import math
import re
import time
from collections import Counter
from functools import cache
from typing import Any, Final, Literal

from app.chatbot import glossary_texts, rule_texts
from app.chatbot._common import ToolInputError, elapsed_ms, refusal
from app.chatbot.legal_corpus import LegalCorpus, load_corpus
from app.chatbot.tools_knowledge import fold
from ekyc.contracts.chatbot import (
    LEGAL_SEARCH_LIMIT_DEFAULT,
    LEGAL_SEARCH_LIMIT_MAX,
    LegalArticleData,
    LegalDocumentOut,
    LegalDocumentTree,
    LegalHit,
    LegalNode,
    LegalNodeSummary,
    LegalOutlineData,
    LegalPart,
    ListLegalData,
    SearchLegalData,
    ToolMeta,
    ToolResponse,
)

SOURCE: Final = "corpus:legal-corpus-v1"
QUERY_MAX: Final = 200
SUGGESTIONS: Final = 3
STOP_WORDS = frozenset(
    "ai bao bon cac can cho cua co da dang de dieu do duoc gi hay hien ho khi khong la "
    "lai luat luc mot nao nay nen nhu o phai qua sao sau se tai thi theo toi trong truoc "
    "tu va ve voi xin and are about can for how is of on the to what when which".split()
)
SUMMARY_FIELDS = set(LegalNodeSummary.model_fields)


def _ok(
    data: LegalArticleData | LegalOutlineData | SearchLegalData | ListLegalData,
    started: float,
) -> dict[str, Any]:
    return (
        ToolResponse(
            status="ok", data=data.model_dump(mode="json"), meta=ToolMeta(source=SOURCE)
        )
        .with_latency(elapsed_ms(started))
        .as_dict()
    )


def _not_found(
    message: str, started: float, suggested: list[str] | None = None
) -> dict[str, Any]:
    answer = refusal("not_found", message, source=SOURCE)
    if suggested:
        answer.data["suggested_refs"] = suggested
    return answer.with_latency(elapsed_ms(started)).as_dict()


def _suggest(ref: str, nodes: dict[str, LegalNode]) -> list[str]:
    exact_case = [key for key in nodes if key.casefold() == ref.casefold()]
    parents = []
    parent = ref
    while "/" in parent:
        parent = parent.rsplit("/", 1)[0]
        if parent in nodes:
            parents.append(parent)
    close = difflib.get_close_matches(ref, nodes, n=SUGGESTIONS, cutoff=0.6)
    return list(dict.fromkeys(exact_case + parents + close))[:SUGGESTIONS]


@cache
def _index() -> tuple[dict[str, LegalNode], dict[str, list[LegalNode]]]:
    nodes = {node.ref: node for node in load_corpus().nodes}
    children: dict[str, list[LegalNode]] = {}
    for node in nodes.values():
        if node.parent is not None:
            children.setdefault(node.parent, []).append(node)
    return nodes, children


def _document_out(corpus: LegalCorpus, doc_id: str) -> LegalDocumentOut:
    doc = next(doc for doc in corpus.documents if doc.doc_id == doc_id)
    return LegalDocumentOut(
        **doc.model_dump(include=set(LegalDocumentOut.model_fields) - {"article_refs"}),
        article_refs=[
            node.ref
            for node in corpus.nodes
            if node.doc_id == doc_id and node.kind == "article"
        ],
    )


def get_legal_tree(doc_id: str) -> LegalDocumentTree | None:
    """One complete document for the reader."""
    corpus = load_corpus()
    if doc_id not in {doc.doc_id for doc in corpus.documents}:
        return None
    return LegalDocumentTree(
        document=_document_out(corpus, doc_id),
        nodes=[node for node in corpus.nodes if node.doc_id == doc_id],
    )


def get_legal_article(ref: str) -> dict[str, Any]:
    """Read one node and its immediate children, including provision text."""
    started = time.perf_counter()
    if not isinstance(ref, str) or not ref.strip():
        return (
            refusal("error", "ref không được để trống.", source=SOURCE)
            .with_latency(elapsed_ms(started))
            .as_dict()
        )
    ref = ref.strip()
    nodes, children = _index()
    row = nodes.get(ref)
    if row is None:
        return _not_found(
            f"Không có điều khoản {ref!r} trong CSDL luật.",
            started,
            _suggest(ref, nodes),
        )
    doc = next(doc for doc in load_corpus().documents if doc.doc_id == row.doc_id)

    def part(node: LegalNode) -> LegalPart:
        return LegalPart(
            **node.model_dump(include=SUMMARY_FIELDS),
            text=node.text if node.kind in {"clause", "point"} else None,
            effective_from=node.effective_from,
            children=[part(child) for child in children.get(node.ref, [])]
            if node.kind == "clause"
            else [],
        )

    return _ok(
        LegalArticleData(
            **row.model_dump(),
            doc_number=doc.doc_number,
            document_title=doc.title,
            version_label=doc.version_label,
            url=doc.url,
            children=[part(node) for node in children.get(ref, [])],
            related_term_ids=[
                term["term_id"]
                for term in glossary_texts.LEGAL_TERMS
                if ref in term["legal_refs"]
            ],
            related_rule_ids=[
                rule for rule, refs in rule_texts.RULE_LEGAL_REFS.items() if ref in refs
            ],
        ),
        started,
    )


def get_legal_outline(doc_id: str | None = None) -> dict[str, Any]:
    """Return one or all tables of contents in document order."""
    started = time.perf_counter()
    corpus = load_corpus()
    if doc_id is not None and doc_id not in {doc.doc_id for doc in corpus.documents}:
        return _not_found("Không tìm thấy văn bản pháp luật được yêu cầu.", started)
    return _ok(
        LegalOutlineData(
            nodes=[
                LegalNodeSummary.model_validate(node.model_dump(include=SUMMARY_FIELDS))
                for node in corpus.nodes
                if node.kind in {"document", "chapter", "section", "article"}
                and (doc_id is None or node.doc_id == doc_id)
            ]
        ),
        started,
    )


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text)) - STOP_WORDS


@cache
def _search_index() -> tuple[
    dict[str, tuple[str, str, set[str], set[str]]], dict[str, float]
]:
    nodes = [
        node
        for node in load_corpus().nodes
        if node.kind in {"article", "clause", "point"}
    ]
    headings = {
        node.ref: fold(node.heading) for node in nodes if node.kind == "article"
    }
    index = {}
    counts: Counter[str] = Counter()
    for node in nodes:
        article = "/".join(node.ref.split("/")[:2])
        head, body = headings[article], fold(node.text)
        title_words, body_words = _words(head), _words(body)
        index[node.ref] = (head, body, title_words, body_words)
        if node.kind == "article":
            counts.update(title_words | body_words)
    weights = {
        word: 1 + math.log((len(headings) + 1) / (count + 1))
        for word, count in counts.items()
    }
    return index, weights


def _glossary_refs(query: str) -> dict[str, str]:
    hits: dict[str, str] = {}
    for term in glossary_texts.LEGAL_TERMS:
        names = [fold(name) for name in (term["term"], *term["aliases"])]
        if any(
            f" {name} " in f" {query} " or f" {query} " in f" {name} " for name in names
        ):
            for ref in term["legal_refs"]:
                hits.setdefault(ref, term["term_id"])
    return hits


def search_legal_articles(
    query: str, doc_id: str | None = None, limit: int = LEGAL_SEARCH_LIMIT_DEFAULT
) -> dict[str, Any]:
    """Rank accent-folded legal headings and wording by matched terms."""
    started = time.perf_counter()
    docs = {doc.doc_id: doc.doc_number for doc in load_corpus().documents}
    try:
        if not isinstance(query, str) or not query.strip() or len(query) > QUERY_MAX:
            raise ToolInputError(f"query phải từ 1 đến {QUERY_MAX} ký tự.")
        if doc_id is not None and doc_id not in docs:
            raise ToolInputError(f"doc_id không hợp lệ: {doc_id!r}.", sorted(docs))
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= LEGAL_SEARCH_LIMIT_MAX
        ):
            raise ToolInputError(f"limit phải từ 1 đến {LEGAL_SEARCH_LIMIT_MAX}.")
    except ToolInputError as bad:
        return bad.response(SOURCE).with_latency(elapsed_ms(started)).as_dict()

    folded = fold(query).strip(" ?!.,:;")
    if not folded:
        return _not_found("Không tìm thấy từ khóa tra cứu.", started)
    wording = re.sub(
        r"\b(?:luu giu|giu)\s+(?=ho so|tai lieu|thong tin)", "luu tru ", folded
    )
    wording = re.sub(r"\b(?:gui|nop) bao cao\b", "bao cao", wording)
    asked = _words(re.sub(r"\b(?:han chot|bao lau|may ngay)\b", "thoi han", wording))
    index, weights = _search_index()
    nodes, _ = _index()
    glossary = _glossary_refs(folded)
    phrase = re.compile(rf"(?<!\w){re.escape(folded)}(?!\w)")
    matches: list[tuple[float, LegalNode, Literal["glossary", "phrase", "words"]]] = []
    for ref, (head, body, title_words, body_words) in index.items():
        row = nodes[ref]
        if doc_id is not None and row.doc_id != doc_id:
            continue
        gloss_hit = ref in glossary
        title_hit = row.kind == "article" and phrase.search(head) is not None
        phrase_hit = title_hit or phrase.search(body) is not None
        matched = asked & body_words
        title_match = asked & title_words if row.kind == "article" else set()
        if not (gloss_hit or phrase_hit or matched or title_match):
            continue
        score = sum(weights[word] for word in sorted(matched))
        if title_match:
            # Rare heading words distinguish the topic from incidental references in the body.
            score += sum(weights[word] ** 2 for word in sorted(title_match))
            score += len(title_match) / len(title_words)
        if row.kind != "article":
            score += 0.15 * sum(weights[word] for word in sorted(matched & title_words))
        how: Literal["glossary", "phrase", "words"]
        if gloss_hit:
            score += 1.0
            how = "glossary"
        elif phrase_hit:
            score += 3.0 if title_hit else 2.0
            how = "phrase"
        else:
            how = "words"
        matches.append((score, row, how))
    # For a verbatim span, prefer the smallest source that contains it.
    exact = {row.ref for _, row, how in matches if how in {"glossary", "phrase"}}
    duplicates = {
        ancestor
        for ref in exact
        for ancestor in exact
        if ref.startswith(f"{ancestor}/") and ancestor not in glossary
    }
    ranked = sorted(
        (match for match in matches if match[1].ref not in duplicates),
        key=lambda match: (
            -match[0],
            len(match[1].text) if match[2] == "phrase" else 0,
        ),
    )
    if not ranked:
        return _not_found(f"Không có điều khoản nào khớp {query!r}.", started)
    data = SearchLegalData(
        query=query.strip(),
        doc_id=doc_id,
        total_matches=len(ranked),
        results=[
            LegalHit(
                **row.model_dump(),
                doc_number=docs[row.doc_id],
                matched_by=how,
                glossary_term_id=glossary.get(row.ref),
            )
            for _, row, how in ranked[:limit]
        ],
    )
    return _ok(data, started)


def list_legal_documents() -> dict[str, Any]:
    """List the official documents and their article counts."""
    started = time.perf_counter()
    corpus = load_corpus()
    return _ok(
        ListLegalData(
            count=len(corpus.documents),
            documents=[
                _document_out(corpus, doc.doc_id)
                for doc in sorted(
                    corpus.documents, key=lambda doc: (doc.issued, doc.doc_id)
                )
            ],
        ),
        started,
    )
