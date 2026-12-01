"""The legal tools (2C) on the checked-in corpus: `get_legal_article`,
`search_legal_articles`, `list_legal_documents`. No database."""

from typing import Any, cast

import pytest

from app.chatbot import tools_legal as t
from app.chatbot.legal_corpus import cited_ref, load_corpus
from app.chatbot.tools_knowledge import glossary
from ekyc.contracts.chatbot import (
    LEGAL_SEARCH_LIMIT_MAX,
    LegalArticleData,
    ListLegalData,
    RefusalData,
    SearchLegalData,
    ToolResponse,
)

LIB = t.corpus_library()
ROWS = {r.ref: r for r in load_corpus().articles}


def _ok(answer: ToolResponse) -> dict[str, Any]:
    out = answer.as_dict()
    ToolResponse.model_validate(out)
    assert out["status"] == "ok", out
    return cast(dict[str, Any], out["data"])


def _refused(answer: ToolResponse, status: str) -> RefusalData:
    out = answer.as_dict()
    assert out["status"] == status, out
    return RefusalData.model_validate(out["data"])


# ---- get_legal_article ------------------------------------------------------------------


def test_article_28_is_word_for_word_with_its_source() -> None:
    d = LegalArticleData.model_validate(_ok(t.article(LIB, "LPCRT_2022/D28")))
    assert d.heading == "Dấu hiệu đáng ngờ trong lĩnh vực ngân hàng"
    assert d.text == ROWS["LPCRT_2022/D28"].text
    assert d.doc_number == "14/2022/QH15"
    assert d.url.startswith("https://datafiles.chinhphu.vn/")
    assert d.effective_from.isoformat() == "2023-03-01"
    assert d.effective_to is None
    assert d.parts == [f"LPCRT_2022/D28/K{k}" for k in range(1, 15)]


def test_a_clause_is_its_own_text() -> None:
    d = LegalArticleData.model_validate(_ok(t.article(LIB, "LPCRT_2022/D28/K2")))
    assert d.clause == "2" and d.point is None
    assert d.text.startswith("Các giao dịch chuyển tiền có giá trị nhỏ")
    assert d.parts == []


def test_an_amended_article_carries_its_new_date() -> None:
    d = LegalArticleData.model_validate(_ok(t.article(LIB, "LPCRT_2022/D33a")))
    assert d.effective_from.isoformat() == "2026-12-01"


@pytest.mark.parametrize(
    ("ref", "first"),
    [
        ("LPCRT_2022/D28/K20", "LPCRT_2022/D28"),
        ("lpcrt_2022/d28", "LPCRT_2022/D28"),
        ("TT27_2025/D9/K3/Pz", "TT27_2025/D9/K3"),
    ],
)
def test_an_unknown_ref_is_not_found_with_the_nearest(ref: str, first: str) -> None:
    refusal = _refused(t.article(LIB, ref), "not_found")
    assert refusal.suggested_refs is not None
    assert refusal.suggested_refs[0] == first
    assert all(s in ROWS for s in refusal.suggested_refs)


def test_a_ref_of_no_document_still_suggests() -> None:
    refusal = _refused(t.article(LIB, "LPCRT_2022/D99"), "not_found")
    assert refusal.suggested_refs and all(s in ROWS for s in refusal.suggested_refs)


@pytest.mark.parametrize("ref", ["", "   ", 28, None])
def test_a_ref_that_is_not_text_is_an_error(ref: object) -> None:
    _refused(t.article(LIB, ref), "error")


# ---- search_legal_articles --------------------------------------------------------------


def test_chia_nho_finds_the_three_cited_clauses_through_the_glossary() -> None:
    """The glossary tier comes first and a ref is given once, so D33a/K1, which also holds
    the words, keeps the glossary label (the tool's ranking rule)."""
    d = SearchLegalData.model_validate(_ok(t.search(LIB, "chia nhỏ", None, 5)))
    assert [(h.ref, h.matched_by, h.glossary_term_id) for h in d.results] == [
        ("LPCRT_2022/D28/K2", "glossary", "chia_nho_giao_dich"),
        ("LPCRT_2022/D29/K3", "glossary", "chia_nho_giao_dich"),
        ("LPCRT_2022/D33a/K1", "glossary", "chia_nho_giao_dich"),
    ]
    assert d.results[2].text.startswith("Chia nhỏ giao dịch")


def test_the_search_ignores_case_and_accents() -> None:
    a = _ok(t.search(LIB, "chia nhỏ", None, 5))
    b = _ok(t.search(LIB, "CHIA NHO", None, 5))
    assert a["results"] == b["results"]


def test_a_phrase_gives_the_most_specific_rows() -> None:
    d = SearchLegalData.model_validate(
        _ok(t.search(LIB, "400.000.000 (bốn trăm triệu) đồng", None, 5))
    )
    assert [h.ref for h in d.results] == ["QD11_2023/D3"]
    d = SearchLegalData.model_validate(
        _ok(t.search(LIB, "giao dịch tài sản mã hóa thành nhiều khoản", None, 5))
    )
    assert [h.ref for h in d.results] == ["LPCRT_2022/D33a/K1"]  # not Điều 33a as well


def test_every_word_is_the_last_resort() -> None:
    d = SearchLegalData.model_validate(
        _ok(t.search(LIB, "ví điện tử rút tiền nhanh", None, 20))
    )
    assert {h.matched_by for h in d.results} == {"all_words"}
    assert "LPCRT_2022/D29/K1" in [h.ref for h in d.results]


def test_doc_id_keeps_one_document() -> None:
    d = SearchLegalData.model_validate(
        _ok(t.search(LIB, "giao dịch đáng ngờ", "TT27_2025", 20))
    )
    assert d.results and {h.doc_id for h in d.results} == {"TT27_2025"}


def test_limit_cuts_the_results_not_the_total() -> None:
    d = SearchLegalData.model_validate(_ok(t.search(LIB, "giao dịch", None, 1)))
    assert len(d.results) == 1 and d.total_matches > 1


def test_the_results_are_in_a_fixed_order() -> None:
    assert t.search(LIB, "giao dịch", None, 20) == t.search(LIB, "giao dịch", None, 20)


def test_nothing_found_is_not_found() -> None:
    refusal = _refused(t.search(LIB, "xyzzy quark", None, 5), "not_found")
    assert refusal.suggested_refs is None


def test_nothing_found_may_suggest_by_heading_words() -> None:
    refusal = _refused(t.search(LIB, "chứng khoán xyzzy", None, 5), "not_found")
    assert refusal.suggested_refs == ["LPCRT_2022/D31"]


@pytest.mark.parametrize(
    ("query", "doc_id", "limit"),
    [
        ("", None, 5),
        ("  ", None, 5),
        (5, None, 5),
        ("x" * 201, None, 5),
        ("giao dịch", "NOPE", 5),
        ("giao dịch", None, 0),
        ("giao dịch", None, LEGAL_SEARCH_LIMIT_MAX + 1),
        ("giao dịch", None, True),
        ("giao dịch", None, "5"),
    ],
)
def test_a_bad_search_is_an_error(query: object, doc_id: object, limit: object) -> None:
    refusal = _refused(t.search(LIB, query, doc_id, limit), "error")
    if doc_id == "NOPE":
        assert refusal.valid_values == ["LPCRT_2022", "QD11_2023", "TT27_2025"]


# ---- list_legal_documents ---------------------------------------------------------------


def test_the_documents_are_listed_oldest_first_with_their_articles() -> None:
    d = ListLegalData.model_validate(_ok(t.documents(LIB)))
    assert d.count == 3
    assert [x.doc_id for x in d.documents] == ["LPCRT_2022", "QD11_2023", "TT27_2025"]
    assert d.documents[2].article_refs == ["TT27_2025/D7", "TT27_2025/D9"]
    assert d.documents[0].article_refs[-1] == "LPCRT_2022/D33a"
    assert d.documents[2].replaced == "09/2023/TT-NHNN"


# ---- the tools and the cited refs -------------------------------------------------------


def test_the_tools_read_the_corpus() -> None:
    out = t.get_legal_article(ref="LPCRT_2022/D28")
    assert out["status"] == "ok" and out["meta"]["source"] == t.SOURCE
    assert t.search_legal_articles(query="chia nhỏ")["status"] == "ok"
    assert t.list_legal_documents()["status"] == "ok"


def test_a_bad_search_is_refused() -> None:
    assert t.search_legal_articles(query="", limit=5)["status"] == "error"
    assert t.search_legal_articles(query="x", limit=0)["status"] == "error"


def test_every_glossary_article_ref_is_in_the_corpus() -> None:
    for entry in glossary():
        for ref in entry.legal_refs:
            if ref.article_ref:
                out = t.get_legal_article(ref=ref.article_ref)
                assert out["status"] == "ok", (entry.term_id, ref.article_ref)


def test_a_point_d_with_stroke_is_written_dd() -> None:
    """The corpus spells the point `đ` as `dd`; the router asks for it that way."""
    assert "TT27_2025/D9/K3/Pdd" in ROWS
    assert t.get_legal_article(ref="TT27_2025/D9/K3/Pdd")["status"] == "ok"


@pytest.mark.parametrize(
    ("doc_id", "article", "ref"),
    [
        ("LPCRT_2022", "Điều 28", "LPCRT_2022/D28"),
        ("LPCRT_2022", "Điều 25 khoản 2", "LPCRT_2022/D25/K2"),
        ("LPCRT_2022", "Điều 33a", "LPCRT_2022/D33a"),
        ("LPCRT_2022", "Điều 27–33 và Điều 33a", None),
        ("QD11_2023", "", None),
    ],
)
def test_a_cited_article_is_a_ref(doc_id: str, article: str, ref: str | None) -> None:
    assert cited_ref(doc_id, article) == ref
