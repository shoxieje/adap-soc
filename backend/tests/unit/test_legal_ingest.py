"""`scripts/legal/ingest_legal_texts.py`: how a legal text becomes corpus rows. Small made-up
texts in the shape `pdftotext` gives; no download, no PDF."""

import importlib.util
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts" / "legal" / "ingest_legal_texts.py"
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ingest_legal_texts", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m: Any = _load()
S = m.SENTINEL


def source(**kw: Any) -> Any:
    base: dict[str, Any] = {
        "doc_id": "DOC_1",
        "doc_number": "1/2099/X",
        "title": "Văn bản mẫu",
        "issuer": "Cơ quan mẫu",
        "issued": date(2099, 1, 1),
        "effective_from": date(2099, 2, 1),
        "status_note": "mẫu",
        "amended_by": None,
        "replaced": None,
        "url": "https://example.invalid/doc.pdf",
        "version_label": "v",
        "articles": {"2": "Phạm vi"},
        "evidence": ("Số: 1/2099/X",),
        "article_count": 3,
    }
    return m.Source(**{**base, **kw})


PAGES = (
    "Người ký: Cổng mẫu\nSố: 1/2099/X\n"
    "Điều 1. Giải thích 1. Một là theo Điều 2. Hai.1\n"
    "Điều 2. Phạm vi2 1. Khoản một: a) điểm a; b) điểm b. 2.3 Khoản hai sửa.\n"
    "1 Luật số 9/2099/QH1 có căn cứ ban hành như sau.\n"
    "2 Điều này được sửa đổi, có hiệu lực kể từ ngày 01 tháng 6 năm 2099.\n"
    "\f7\n"
    "Điều 3. Hiệu lực Theo Luật số 14/2022/QH15 thi hành.\n"
    "3 Khoản này được sửa đổi, có hiệu lực kể từ ngày 01 tháng 9 năm 2099. tiếp\n"
)


def test_the_footnotes_leave_the_body_and_their_markers_become_sentinels() -> None:
    body, notes = m.clean(PAGES, footnotes=True)
    assert sorted(notes) == [1, 2, 3]
    assert notes[3].endswith("năm 2099. tiếp")  # the rest of the page is the footnote
    assert f"Hai.{S}1{S}" in body
    assert f"Phạm vi{S}2{S}" in body
    assert f"2.{S}3{S} Khoản" in body
    assert "QH15" in body  # a code is not a marker
    assert "Người ký" not in body and " 7 " not in body


def test_a_footnote_line_may_hold_the_start_of_the_next() -> None:
    text = (
        "Điều 1. A.1 Điều 2. B.2\n1 Khoản này được sửa đổi. 2 Điều này được bổ sung.\n"
    )
    _, notes = m.clean(text, footnotes=True)
    assert notes == {1: "Khoản này được sửa đổi.", 2: "Điều này được bổ sung."}


def test_a_missing_marker_fails() -> None:
    with pytest.raises(m.IngestError, match="footnote 2"):
        m.mark_footnotes("chữ1 rồi Điều 2 và Luật số 9/2099/QH2 nữa", [1, 2])


def test_an_article_is_a_heading_in_order_not_a_reference() -> None:
    body, _ = m.clean(PAGES, footnotes=True)
    labels = [label for label, _ in m.split_articles(body)]
    assert labels == ["1", "2", "3"]  # "theo Điều 2." inside Điều 1 is a reference


def test_an_added_article_follows_its_number() -> None:
    text = "Điều 1. A. Điều 1a. B. Điều 2. C. Điều 4. D."
    assert [label for label, _ in m.split_articles(text)] == ["1", "1a", "2"]


def test_an_article_splits_into_clauses_and_points_with_their_dates() -> None:
    body, notes = m.clean(PAGES, footnotes=True)
    raw = dict(m.split_articles(body))["2"]
    rows = {r["ref"]: r for r in m.article_rows(source(), "2", raw, notes)}
    assert list(rows) == [
        "DOC_1/D2",
        "DOC_1/D2/K1",
        "DOC_1/D2/K1/Pa",
        "DOC_1/D2/K1/Pb",
        "DOC_1/D2/K2",
    ]
    assert rows["DOC_1/D2"]["heading"] == "Phạm vi"
    assert rows["DOC_1/D2/K1/Pb"]["text"] == "điểm b."
    assert rows["DOC_1/D2/K2"]["text"] == "Khoản hai sửa."
    assert S not in rows["DOC_1/D2"]["text"]
    # the article's footnote dates it and its parts; the clause's own one dates the clause
    assert rows["DOC_1/D2/K1"]["effective_from"] == "2099-06-01"
    assert rows["DOC_1/D2/K2"]["effective_from"] == "2099-09-01"
    # the article row holds every clause, so its wording dates from the latest of them
    assert rows["DOC_1/D2"]["effective_from"] == "2099-09-01"


def test_a_point_letter_d_bar_is_ascii_in_the_ref() -> None:
    text = "Điều 2. Phạm vi 1. Gồm: a) một; b) hai; c) ba; d) bốn; đ) năm."
    rows = m.article_rows(source(), "2", text.removeprefix("Điều 2. "), {})
    assert rows[-1]["ref"] == "DOC_1/D2/K1/Pdd"
    assert rows[-1]["point"] == "đ"


def test_a_wrong_heading_fails() -> None:
    with pytest.raises(m.IngestError, match="heading"):
        m.article_rows(source(articles={"2": "Đối tượng"}), "2", "Phạm vi 1. X.", {})


def test_a_document_without_its_evidence_or_its_articles_fails() -> None:
    text = PAGES.replace("Số: 1/2099/X", "Số: 2/2099/X")
    with pytest.raises(m.IngestError, match="is not in the text"):
        m.build(source(footnotes=True), text, "0" * 64, "2099-01-01T00:00:00+00:00")
    with pytest.raises(m.IngestError, match="articles found"):
        m.build(
            source(footnotes=True, article_count=4),
            PAGES,
            "0" * 64,
            "2099-01-01T00:00:00+00:00",
        )


def test_build_gives_the_document_and_the_asked_rows() -> None:
    doc, rows = m.build(
        source(footnotes=True), PAGES, "0" * 64, "2099-01-01T00:00:00+00:00"
    )
    assert doc["doc_id"] == "DOC_1"
    assert doc["articles_in_document"] == 3
    assert doc["source_sha256"] == "0" * 64
    assert {r["article"] for r in rows} == {"2"}


def test_the_end_marker_cuts_the_signature() -> None:
    raw = "Hiệu lực 1. Có hiệu lực./. KT. THỦ TƯỚNG Người Ký"
    rows = m.article_rows(
        source(articles={"4": "Hiệu lực"}, end_marker="./."), "4", raw, {}
    )
    assert rows[0]["text"] == "1. Có hiệu lực."
