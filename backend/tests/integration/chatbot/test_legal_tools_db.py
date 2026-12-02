"""The legal tools (2C) on Postgres, on the rows `init_db` seeded from the corpus."""

from typing import Any, cast

from sqlmodel import Session

from app.chatbot.registry import build_tool_registry
from app.chatbot.tools_knowledge import glossary
from app.chatbot.tools_legal import (
    corpus_library,
    get_legal_article,
    list_legal_documents,
    read_library,
    search_legal_articles,
)
from ekyc.contracts.chatbot import (
    LegalArticleData,
    ListLegalData,
    RefusalData,
    SearchLegalData,
    ToolResponse,
)
from ekyc.contracts.chatbot_api import validate_tool_output


def _valid(name: str, out: dict[str, Any], status: str = "ok") -> dict[str, Any]:
    ToolResponse.model_validate(out)
    validate_tool_output(name, out)
    assert out["status"] == status, out
    return cast(dict[str, Any], out["data"])


def test_the_database_holds_the_corpus(db: Session) -> None:
    assert read_library(db) == corpus_library()


def test_article_28_word_for_word(db: Session) -> None:
    d = LegalArticleData.model_validate(
        _valid("get_legal_article", get_legal_article(db, ref="LPCRT_2022/D28"))
    )
    assert d.heading == "Dấu hiệu đáng ngờ trong lĩnh vực ngân hàng"
    assert d.text.startswith("1. Có sự thay đổi đột biến trong doanh số giao dịch")
    assert d.url == (
        "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf"
    )
    assert len(d.parts) == 14


def test_chia_nho_finds_article_28_clause_2_first(db: Session) -> None:
    d = SearchLegalData.model_validate(
        _valid("search_legal_articles", search_legal_articles(db, query="chia nhỏ"))
    )
    assert d.results[0].ref == "LPCRT_2022/D28/K2"


def test_a_wrong_ref_is_not_found_with_the_nearest(db: Session) -> None:
    out = get_legal_article(db, ref="LPCRT_2022/D28/K99")
    refusal = RefusalData.model_validate(_valid("get_legal_article", out, "not_found"))
    assert refusal.suggested_refs and refusal.suggested_refs[0] == "LPCRT_2022/D28"


def test_the_documents(db: Session) -> None:
    d = ListLegalData.model_validate(
        _valid("list_legal_documents", list_legal_documents(db))
    )
    assert [x.doc_number for x in d.documents] == [
        "14/2022/QH15",
        "11/2023/QĐ-TTg",
        "27/2025/TT-NHNN",
    ]


def test_the_registry_reaches_the_legal_tools(db: Session) -> None:
    tools = build_tool_registry(db)
    out = tools["get_legal_article"](ref="QD11_2023/D3")
    assert "400.000.000" in _valid("get_legal_article", out)["text"]


def test_every_glossary_article_ref_is_in_the_database(db: Session) -> None:
    for entry in glossary():
        for ref in entry.legal_refs:
            if ref.article_ref:
                out = get_legal_article(db, ref=ref.article_ref)
                assert out["status"] == "ok", (entry.term_id, ref.article_ref)
