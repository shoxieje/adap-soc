"""The chatbot's banking glossary (`lookup_banking_term`): terms from the repo's own docs and
code (group A) and the reviewed legal and business terms (group B)."""

import re
import time
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.chatbot import glossary_texts as g
from app.chatbot.legal_corpus import load_corpus
from app.chatbot.tools_knowledge import (
    fold,
    glossary,
    list_aml_rules,
    lookup_banking_term,
)
from ekyc.contracts.chatbot import GlossaryEntry, RefusalData, ToolResponse

REPO = Path(__file__).resolve().parents[3]
CATALOG = [r["rule_id"] for r in list_aml_rules()["data"]["rules"]]
REQUIRED = (
    "term_id",
    "term_vi",
    "term_en",
    "definition_vi",
    "relevance_in_system",
    "related_rule_ids",
    "standard_reference",
)
ENTRIES = glossary()
BY_ID = {e.term_id: e for e in ENTRIES}
LEGAL_BY_ID = {t["term_id"]: t for t in g.LEGAL_TERMS}


def look(term: object) -> dict[str, Any]:
    return lookup_banking_term(term=term)


def found(term: object) -> str:
    out = look(term)
    assert out["status"] == "ok", out
    term_id: str = out["data"]["term_id"]
    return term_id


# ---- matching ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("asked", "term_id"),
    [
        ("Giao dịch đáng ngờ", "giao_dich_dang_ngo"),  # the term
        ("STR", "giao_dich_dang_ngo"),  # an alias
        ("smurfing", "chia_nho_giao_dich"),
        ("structuring", "chia_nho_giao_dich"),
        ("mule account", "tai_khoan_trung_chuyen"),
        ("SHAP", "shap"),
        ("fx_v1", "fx_v1"),
        ("Bỏ qua", "nut_quyet_dinh_hitl"),
        ("scatter_gather", "kieu_phan_tan_roi_gom"),
    ],
)
def test_a_term_is_found_by_its_name_or_an_alias(asked: str, term_id: str) -> None:
    assert found(asked) == term_id


@pytest.mark.parametrize(
    "asked",
    [
        "giao dich dang ngo",  # no diacritics
        "GIAO DỊCH ĐÁNG NGỜ",  # upper case
        "  Giao   dịch  đáng ngờ \n",  # extra spaces
        "Giao Dich Dang Ngo",
    ],
)
def test_matching_ignores_case_diacritics_and_extra_spaces(asked: str) -> None:
    assert found(asked) == "giao_dich_dang_ngo"


@pytest.mark.parametrize(
    "asked", ["Khoá tài khoản", "Khóa tài khoản", "khoa tai khoan"]
)
def test_both_spellings_of_khoa_are_found(asked: str) -> None:
    assert found(asked) == "nut_quyet_dinh_hitl"


@pytest.mark.parametrize("asked", ["quantum_astrology", "AML_R01", "giao dịch"])
def test_an_unknown_term_is_not_found_with_the_known_terms(asked: str) -> None:
    out = look(asked)
    assert out["status"] == "not_found"
    assert out["data"]["valid_values"] == [e.term_vi for e in ENTRIES]
    ToolResponse.model_validate(out)


@pytest.mark.parametrize("asked", ["", "   ", None, 7])
def test_an_empty_term_is_an_error(asked: object) -> None:
    out = look(asked)
    assert out["status"] == "error"
    assert "term" in out["data"]["error"]


def test_no_two_terms_share_a_folded_name() -> None:
    keys = [fold(k) for e in ENTRIES for k in (e.term_vi, *e.aliases)]
    assert len(keys) == len(set(keys))


# ---- the answer -------------------------------------------------------------------------


@pytest.mark.parametrize("term_id", list(BY_ID))
def test_every_term_answers_the_contract_fields(term_id: str) -> None:
    out = look(BY_ID[term_id].term_vi)
    assert out["status"] == "ok"
    ToolResponse.model_validate(out)
    data = out["data"]
    assert GlossaryEntry.model_validate(data).model_dump() == data
    for key in REQUIRED:
        assert key in data
    for key in set(REQUIRED) - {"related_rule_ids"}:
        assert isinstance(data[key], str) and data[key].strip(), (term_id, key)
    assert isinstance(data["related_rule_ids"], list)
    assert isinstance(data["legal_refs"], list)


def test_related_rule_ids_are_catalog_codes() -> None:
    for e in ENTRIES:
        assert set(e.related_rule_ids) <= set(CATALOG), e.term_id


def test_the_catalog_answers_fast() -> None:
    started = time.perf_counter()
    look("smurfing")
    look("không có")
    assert time.perf_counter() - started < 0.5


# ---- group B: legal and business terms -------------------------------------------------


def test_every_legal_reference_points_at_a_known_document() -> None:
    for term in g.LEGAL_TERMS:
        for doc, _ in term["legal"]:
            assert doc in g.LEGAL_REFS, (term["term_id"], doc)


@pytest.mark.parametrize("doc", list(g.LEGAL_REFS))
def test_every_legal_document_has_a_link_and_its_dates(doc: str) -> None:
    ref = g.LEGAL_REFS[doc]
    assert ref["url"].startswith("https://")
    issued = date.fromisoformat(ref["issued"])
    assert date.fromisoformat(ref["effective_from"]) >= issued


@pytest.mark.parametrize("term_id", list(LEGAL_BY_ID))
def test_a_group_b_term_has_its_reviewed_extras(term_id: str) -> None:
    extra = g.GLOSSARY_B_EXTRA[term_id]
    e = BY_ID[term_id]
    assert e.term_en == extra["term_en"]
    assert e.relevance_in_system == extra["relevance_in_system"]
    assert e.definition_vi == LEGAL_BY_ID[term_id]["definition_vi"]
    assert e.term_vi == LEGAL_BY_ID[term_id]["term"]


def test_group_b_extras_cover_exactly_the_legal_terms() -> None:
    assert set(g.GLOSSARY_B_EXTRA) == set(LEGAL_BY_ID)


@pytest.mark.parametrize("term_id", [t["term_id"] for t in g.LEGAL_TERMS if t["legal"]])
def test_standard_reference_is_built_from_the_legal_refs(term_id: str) -> None:
    term = LEGAL_BY_ID[term_id]
    expected = "; ".join(
        f"{g.LEGAL_REFS[doc]['doc_number']} – {article}"
        if article
        else g.LEGAL_REFS[doc]["doc_number"]
        for doc, article in term["legal"]
    )
    e = BY_ID[term_id]
    assert e.standard_reference == expected
    assert [r.article for r in e.legal_refs] == [a for _, a in term["legal"]]
    for ref, (doc, _) in zip(e.legal_refs, term["legal"], strict=True):
        src = g.LEGAL_REFS[doc]
        assert (ref.doc_number, ref.url, ref.issued, ref.effective_from) == (
            src["doc_number"],
            src["url"],
            src["issued"],
            src["effective_from"],
        )
        assert (ref.title, ref.status_note) == (src["title"], src["status_note"])


@pytest.mark.parametrize(
    "term_id", [t["term_id"] for t in g.LEGAL_TERMS if not t["legal"]]
)
def test_a_term_with_no_legal_text_uses_its_reviewed_reference(term_id: str) -> None:
    e = BY_ID[term_id]
    assert e.standard_reference == g.GLOSSARY_B_EXTRA[term_id]["standard_reference"]
    assert e.legal_refs == []


def test_the_suspicious_transaction_definition_leaves_the_app_to_relevance() -> None:
    e = BY_ID["giao_dich_dang_ngo"]
    assert "Trong ứng dụng này" not in e.definition_vi
    assert "thẩm định viên" in e.relevance_in_system


def test_no_old_mock_citation_is_left() -> None:
    for e in ENTRIES:
        text = f"{e.standard_reference} {e.definition_vi} {e.relevance_in_system}"
        for old in ("Rec. 20", "3-Stage", "Typologies", "FATF Recommendations"):
            assert old not in text, (e.term_id, old)


# ---- group A: terms from the repo ------------------------------------------------------


def _refs(source_ref: str) -> list[tuple[str, int, int]]:
    out = []
    for part in source_ref.split("; "):
        path, _, lines = part.partition(":")
        first, _, last = lines.partition("-")
        out.append((path, int(first) if first else 0, int(last or first or 0)))
    return out


@pytest.mark.parametrize("term", g.REPO_TERMS, ids=lambda t: t["term_id"])
def test_a_group_a_source_points_at_lines_that_exist(term: g.RepoTerm) -> None:
    for path, first, last in _refs(term["source_ref"]):
        file = REPO / path
        assert file.is_file(), path
        if first:
            n = len(file.read_text(encoding="utf-8").splitlines())
            assert 1 <= first <= last <= n, (path, first, last, n)


@pytest.mark.parametrize("term", g.REPO_TERMS, ids=lambda t: t["term_id"])
def test_a_group_a_term_uses_one_supplied_line(term: g.RepoTerm) -> None:
    term_en, relevance = g.GLOSSARY_A_EXTRA[term["extra"]]
    e = BY_ID[term["term_id"]]
    assert e.relevance_in_system == relevance
    assert e.term_en == term.get("term_en", term_en)
    assert e.standard_reference == f"Nguồn trong repo: {term['source_ref']}"
    assert e.legal_refs == []


def test_every_supplied_group_a_line_is_used() -> None:
    assert {t["extra"] for t in g.REPO_TERMS} == set(g.GLOSSARY_A_EXTRA)


def test_a_laundering_pattern_is_named_as_in_the_ibm_data() -> None:
    log = (REPO / "docs/logs/experiment-log.md").read_text(encoding="utf-8")
    line = log.splitlines()[25]  # experiment-log.md:26
    patterns = [t for t in g.REPO_TERMS if "term_en" in t]
    assert len(patterns) == 4
    for t in patterns:
        assert f"{t['term_en']} " in line, t["term_id"]


@pytest.mark.parametrize("term", g.REPO_TERMS, ids=lambda t: t["term_id"])
def test_a_group_a_term_relates_the_codes_its_relevance_names(term: g.RepoTerm) -> None:
    relevance = g.GLOSSARY_A_EXTRA[term["extra"]][1]
    named = [c for c in CATALOG if re.search(rf"\b{re.escape(c)}\b", relevance)]
    assert sorted(term["related_rule_ids"]) == sorted(named)


def test_each_laundering_pattern_has_its_own_definition() -> None:
    patterns = [t for t in g.REPO_TERMS if "term_en" in t]
    definitions = [t["definition_vi"] for t in patterns]
    assert len(set(definitions)) == len(definitions) == 4


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (*_strings(k), *_strings(v))]
    if isinstance(value, list | tuple):
        return [s for v in value for s in _strings(v)]
    return []


def test_no_glossary_text_holds_a_placeholder() -> None:
    data = (
        g.LEGAL_REFS,
        g.LEGAL_TERMS,
        g.GLOSSARY_B_EXTRA,
        g.GLOSSARY_A_EXTRA,
        g.REPO_TERMS,
    )
    for text in _strings(data):
        assert "<" not in text, text


@pytest.mark.parametrize("asked", ["test", "validation"])
def test_a_bare_test_or_validation_is_not_a_term(asked: str) -> None:
    assert look(asked)["status"] == "not_found"


@pytest.mark.parametrize("asked", ["tập test", "Tập validation", "tap test"])
def test_the_split_sets_are_found_by_their_vietnamese_names(asked: str) -> None:
    assert found(asked) == "tap_chon_nguong_tap_danh_gia"


# ---- hints when a term is not found ----------------------------------------------------


def _hints(asked: str) -> dict[str, Any]:
    out = look(asked)
    assert out["status"] == "not_found", out
    RefusalData.model_validate(out["data"])
    data: dict[str, Any] = out["data"]
    return data


@pytest.mark.parametrize(
    "asked",
    ["pass-through", "PASS_THROUGH", "pass through", "chuyển tiếp", "Chuyen tiep"],
)
def test_a_rule_code_or_name_points_at_the_rule_tool(asked: str) -> None:
    data = _hints(asked)
    assert data["suggested_tool"] == "get_aml_rule_detail"
    assert data["suggested_rule_ids"] == ["PASS_THROUGH"]
    assert data["suggested_term_ids"] is None


def test_a_reason_code_points_at_the_rule_tool() -> None:
    assert _hints("short_cycle")["suggested_rule_ids"] == ["SHORT_CYCLE"]


def _citing(doc: str | None, article: int | None) -> list[str]:
    """The group B terms whose legal references cite `doc` and article `article`."""
    out = []
    for t in g.LEGAL_TERMS:
        for d, art in t["legal"]:
            numbers = {
                n
                for a, b in re.findall(r"Điều (\d+)(?:–(\d+))?", art)
                for n in range(int(a), int(b or a) + 1)
            }
            if (doc is None or d == doc) and (article is None or article in numbers):
                out.append(t["term_id"])
                break
    return out


def test_an_article_points_at_the_terms_that_cite_it() -> None:
    data = _hints("Điều 28")
    assert set(data["suggested_term_ids"]) == {
        "chia_nho_giao_dich",
        "giao_dich_dang_ngo",
    }
    assert data["suggested_term_ids"] == _citing(None, 28)
    assert data["suggested_tool"] is None and data["suggested_rule_ids"] is None


@pytest.mark.parametrize(
    ("asked", "article"), [("điều 30", 30), ("Dieu 25", 25), ("Điều 7", 7)]
)
def test_an_article_inside_a_range_or_a_clause_is_found(
    asked: str, article: int
) -> None:
    assert _hints(asked)["suggested_term_ids"] == _citing(None, article)


def test_an_article_with_a_letter_is_found() -> None:
    assert _hints("Điều 33a")["suggested_term_ids"] == [
        "giao_dich_dang_ngo",
        "chia_nho_giao_dich",
    ]


@pytest.mark.parametrize(
    ("asked", "doc"),
    [("27/2025", "TT_27_2025"), ("14/2022", "LPCRT_2022"), ("11/2023", "QD_11_2023")],
)
def test_a_document_number_points_at_the_terms_that_cite_it(
    asked: str, doc: str
) -> None:
    assert _hints(asked)["suggested_term_ids"] == _citing(doc, None)


def test_an_alias_still_wins_over_a_hint() -> None:
    assert found("Thông tư 27") == "thong_tu_27_2025"


@pytest.mark.parametrize("asked", ["money", "Điều 999", "điều", "2027/2025"])
def test_an_unknown_term_has_no_hint(asked: str) -> None:
    data = _hints(asked)
    assert data["suggested_tool"] is None
    assert data["suggested_rule_ids"] is None
    assert data["suggested_term_ids"] is None


def test_a_hint_never_matches_part_of_a_name() -> None:
    # "pass" is part of PASS_THROUGH's code, never a match for it
    assert _hints("pass")["suggested_rule_ids"] is None


# ---- the reviewer's decision buttons ---------------------------------------------------


def test_the_decision_buttons_name_their_backend_actions() -> None:
    e = BY_ID["nut_quyet_dinh_hitl"]
    assert e.term_en == (
        "Dismiss / Watch / Lock account (backend actions: approve / request_documents / reject)"
    )
    assert "approve, request_documents và reject" in e.relevance_in_system
    assert "Bỏ qua và Theo dõi đều gỡ hạn chế" in e.relevance_in_system


@pytest.mark.parametrize("asked", ["approve", "request_documents", "reject"])
def test_the_backend_actions_find_the_buttons(asked: str) -> None:
    assert found(asked) == "nut_quyet_dinh_hitl"


@pytest.mark.parametrize(
    ("term_id", "article_refs"),
    [
        (
            "chia_nho_giao_dich",
            ["LPCRT_2022/D28/K2", "LPCRT_2022/D29/K3", "LPCRT_2022/D33a/K1"],
        ),
        ("giao_dich_gia_tri_lon", ["LPCRT_2022/D25/K2", None]),  # QĐ 11 as a whole
        (
            "giao_dich_dang_ngo",
            ["LPCRT_2022/D26", None, "TT27_2025/D7"],
        ),  # 27–33a: a group
        ("chuyen_tien_dien_tu_phai_bao_cao", ["TT27_2025/D9"]),
    ],
)
def test_a_cited_article_names_its_ref_in_the_legal_corpus(
    term_id: str, article_refs: list[str | None]
) -> None:
    assert [r.article_ref for r in BY_ID[term_id].legal_refs] == article_refs


def test_every_article_ref_is_in_the_legal_corpus() -> None:
    refs = {r.ref for r in load_corpus().articles}
    cited = [r.article_ref for e in ENTRIES for r in e.legal_refs if r.article_ref]
    assert cited and set(cited) <= refs


def test_every_legal_link_is_the_official_source_of_the_legal_database() -> None:
    """The glossary links a document where the legal corpus (and so `legal_document`) was
    read from: the official file, not a page about it."""
    official = {d.doc_number: d.url for d in load_corpus().documents}
    for key, ref in g.LEGAL_REFS.items():
        assert ref["url"] == official[ref["doc_number"]], key


def test_structuring_cites_the_three_clauses_in_their_sectors() -> None:
    """D28/K2 (banking) first, then D29/K3 (payment intermediaries) and D33a/K1 (crypto)."""
    rows = {r.ref: r for r in load_corpus().articles}
    entry = BY_ID["chia_nho_giao_dich"]
    refs = [r.article_ref for r in entry.legal_refs]
    assert refs == ["LPCRT_2022/D28/K2", "LPCRT_2022/D29/K3", "LPCRT_2022/D33a/K1"]
    assert [rows[str(ref)].heading for ref in refs] == [
        "Dấu hiệu đáng ngờ trong lĩnh vực ngân hàng",
        "Dấu hiệu đáng ngờ trong lĩnh vực trung gian thanh toán",
        "Dấu hiệu đáng ngờ trong lĩnh vực tài sản mã hóa",
    ]
    assert rows["LPCRT_2022/D33a/K1"].text.startswith("Chia nhỏ giao dịch")
    assert entry.related_rule_ids == ["RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT"]
    assert set(entry.related_rule_ids) <= set(CATALOG)
