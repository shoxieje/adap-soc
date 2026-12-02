"""Legal tools over the checked-in corpus, with no network or database."""

from typing import Any

import pytest

from app.chatbot import glossary_texts, rule_texts, tools_legal
from app.chatbot.legal_corpus import load_corpus
from app.chatbot.tools_knowledge import get_aml_rule_detail, glossary, list_aml_rules
from ekyc.contracts.chatbot import (
    LegalArticleData,
    LegalOutlineData,
    ListLegalData,
    SearchLegalData,
)


def data(result: dict[str, Any]) -> Any:
    assert result["status"] == "ok", result
    return result["data"]


def test_outline_covers_all_articles_in_order_with_no_body_text() -> None:
    raw = data(tools_legal.get_legal_outline())
    assert all("text" not in node for node in raw["nodes"])
    outline = LegalOutlineData.model_validate(raw)
    assert sum(node.kind == "article" for node in outline.nodes) == 85
    by_ref = {node.ref: node for node in outline.nodes}
    assert by_ref["LPCRT_2022/D9"].parent == "LPCRT_2022/CII/M1"
    assert by_ref["LPCRT_2022/CII/M1"].parent == "LPCRT_2022/CII"
    assert by_ref["TT27_2025/D10"].parent == "TT27_2025"
    assert by_ref["QD11_2023/D4"].source_url.endswith("#page=1")
    assert len(data(tools_legal.get_legal_outline("QD11_2023"))["nodes"]) == 5
    assert tools_legal.get_legal_outline("MISSING")["status"] == "not_found"


def test_a_node_returns_verbatim_descendants_and_linked_catalog_entries() -> None:
    article = LegalArticleData.model_validate(
        data(tools_legal.get_legal_article("TT27_2025/D10"))
    )
    assert article.heading == "Hình thức và thời hạn báo cáo dữ liệu điện tử"
    assert article.path == f"{article.document_title} › Điều 10"
    assert article.source_page == 16
    assert article.source_url == f"{article.url}#page=16"
    point = article.children[0].children[1]
    assert point.ref == "TT27_2025/D10/K1/Pb"
    assert point.text and point.text.startswith("Đối tượng báo cáo được phép")
    assert point.effective_from.isoformat() == "2026-01-01"
    clause = data(tools_legal.get_legal_article("LPCRT_2022/D28/K2"))
    assert "RAPID_FAN_OUT" in clause["related_rule_ids"]
    assert "chia_nho_giao_dich" in clause["related_term_ids"]


@pytest.mark.parametrize(
    ("ref", "suggested"),
    [
        ("LPCRT_2022/D28/K20", "LPCRT_2022/D28"),
        ("lpcrt_2022/d28", "LPCRT_2022/D28"),
        ("TT27_2025/D9/K3/Pz", "TT27_2025/D9/K3"),
    ],
)
def test_unknown_provisions_suggest_the_nearest_existing_node(
    ref: str, suggested: str
) -> None:
    out = tools_legal.get_legal_article(ref)
    assert out["status"] == "not_found"
    assert out["data"]["suggested_refs"][0] == suggested


def test_lexical_search_ranks_headings_on_partial_accent_folded_queries() -> None:
    query = "hạn gửi báo cáo"
    plain = "HAN GUI BAO CAO"
    answers = SearchLegalData.model_validate(
        data(tools_legal.search_legal_articles(query, "LPCRT_2022", 3))
    )
    assert answers.results[0].ref == "LPCRT_2022/D37"
    assert all(
        hit.doc_id == "LPCRT_2022" and hit.source_url and hit.path
        for hit in answers.results
    )
    assert answers.total_matches > len(answers.results)
    assert (
        data(tools_legal.search_legal_articles(plain, "LPCRT_2022", 3))["results"]
        == data(tools_legal.search_legal_articles(query, "LPCRT_2022", 3))["results"]
    )


def test_glossary_aliases_rank_the_three_sector_specific_structuring_clauses() -> None:
    hits = data(tools_legal.search_legal_articles("chia nhỏ", limit=3))["results"]
    assert {(hit["ref"], hit["matched_by"]) for hit in hits} == {
        ("LPCRT_2022/D28/K2", "glossary"),
        ("LPCRT_2022/D29/K3", "glossary"),
        ("LPCRT_2022/D33a/K1", "glossary"),
    }


@pytest.mark.parametrize(
    ("query", "article"),
    [
        ("Thời hạn gửi báo cáo cho giao dịch đáng ngờ", "D37"),
        ("Hạn chót nộp báo cáo đối với giao dịch đáng ngờ là bao lâu?", "D37"),
        ("Tổ chức cần giữ hồ sơ bao lâu sau khi đóng tài khoản", "D38"),
        ("Xác minh thông tin nhận biết khách hàng bằng giấy tờ", "D12"),
    ],
)
def test_legal_topic_qualifiers_rank_the_relevant_article_first(
    query: str, article: str
) -> None:
    hits = data(tools_legal.search_legal_articles(query, limit=3))["results"]
    assert hits[0]["ref"].split("/")[:2] == ["LPCRT_2022", article]


def test_lexical_search_prefers_the_exact_clause_and_refuses_empty_inputs() -> None:
    out = data(
        tools_legal.search_legal_articles(
            "giao dịch tài sản mã hóa thành nhiều khoản", limit=1
        )
    )
    assert out["results"][0]["ref"] == "LPCRT_2022/D33a/K1"
    assert tools_legal.search_legal_articles("xyzzy quark")["status"] == "not_found"
    assert tools_legal.search_legal_articles("   ")["status"] == "error"
    assert tools_legal.search_legal_articles("rửa tiền", "NOPE")["status"] == "error"
    assert tools_legal.search_legal_articles("rửa tiền", limit=0)["status"] == "error"


def test_list_documents_includes_article_counts_and_refs_in_order() -> None:
    docs = ListLegalData.model_validate(
        data(tools_legal.list_legal_documents())
    ).documents
    assert [(doc.doc_id, doc.articles_in_document) for doc in docs] == [
        ("LPCRT_2022", 68),
        ("QD11_2023", 4),
        ("TT27_2025", 13),
    ]
    assert docs[0].article_refs[-1] == "LPCRT_2022/D66"
    assert docs[2].article_refs[-1] == "TT27_2025/D13"


def test_every_catalog_cross_reference_resolves() -> None:
    nodes = {node.ref: node for node in load_corpus().nodes}
    rule_ids = {rule["rule_id"] for rule in data(list_aml_rules())["rules"]}
    glossary_ids = {term.term_id for term in glossary()}
    for term in glossary_texts.LEGAL_TERMS:
        for ref in term["legal_refs"]:
            assert ref in nodes, (term["term_id"], ref)
            assert (
                term["term_id"]
                in data(tools_legal.get_legal_article(ref))["related_term_ids"]
            )
    for term_data in glossary():
        assert set(term_data.related_rule_ids) <= rule_ids
        for cite in term_data.legal_refs:
            assert cite.source_url == nodes[cite.ref].source_url
    assert set(glossary_texts.EXTERNAL_REFS) <= glossary_ids
    for rule, refs in rule_texts.RULE_LEGAL_REFS.items():
        assert rule in rule_ids
        for ref in refs:
            assert ref in nodes, (rule, ref)
            assert rule in data(tools_legal.get_legal_article(ref))["related_rule_ids"]
        assert [
            cite["ref"] for cite in data(get_aml_rule_detail(rule))["legal_refs"]
        ] == list(refs)


def test_law_reader_lists_backlinks_to_the_exact_provision() -> None:
    from unittest.mock import sentinel

    from app.api.routes.chat import read_law

    tree = read_law("LPCRT_2022", sentinel.reviewer)
    assert [(item.kind, item.id) for item in tree.cited_by["LPCRT_2022/D28/K1"]] == [
        ("rule", "T1"),
        ("rule", "PASS_THROUGH"),
    ]
    assert ("glossary", "chia_nho_giao_dich") in {
        (item.kind, item.id) for item in tree.cited_by["LPCRT_2022/D28/K2"]
    }
    assert [(item.kind, item.id) for item in tree.cited_by["LPCRT_2022/D28"]] == [
        ("glossary", "giao_dich_dang_ngo"),
    ]
    assert "TT27_2025/D9" not in tree.cited_by
