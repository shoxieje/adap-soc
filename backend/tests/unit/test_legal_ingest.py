"""Legal ingest from synthetic page text and bold-heading lines."""

from datetime import date
from typing import Any

import pytest

from scripts.legal import ingest_legal_texts as ingest


def source(**changes: Any) -> ingest.Source:
    fields: dict[str, Any] = {
        "doc_id": "DOC_1",
        "doc_number": "1/2099/X",
        "title": "Văn bản mẫu",
        "issuer": "Cơ quan mẫu",
        "issued": date(2099, 1, 1),
        "effective_from": date(2099, 2, 1),
        "status_note": "Mẫu",
        "amended_by": None,
        "replaced": None,
        "url": "https://example.invalid/doc.pdf",
        "version_label": "v",
        "evidence": ("Số: 1/2099/X",),
        "article_count": 3,
        "footnote_count": 3,
        **changes,
    }
    return ingest.Source(**fields)


PAGES = (
    "Số: 1/2099/X\nVĂN BẢN MẪU\n"
    "Chương I\nNHỮNG QUY ĐỊNH CHUNG\n"
    "Điều 1. Giải thích\nTheo Điều 2. Nội dung.1\n"
    "Mục 1\nPHẠM VI\n"
    "Điều 2. Một tiêu đề\nchia trên hai dòng2\n"
    "1. Khoản một:\na) điểm a;\n"
    "1\nLuật số 9/2099/QH1 có căn cứ ban hành như sau.\n"
    "2 Điều này được sửa đổi, có hiệu lực kể từ ngày 01 tháng 6 năm 2099.\n"
    "\f2\n"
    "b) điểm b.\n2.3 Khoản hai sửa.\n"
    "Điều 2a. (được bãi bỏ)\n"
    "3 Khoản này được sửa đổi, có hiệu lực kể từ ngày 01 tháng 9 năm 2099.\n"
)
BOLD = (
    frozenset(
        {
            "Chương I",
            "NHỮNG QUY ĐỊNH CHUNG",
            "Điều 1. Giải thích",
            "Mục 1",
            "PHẠM VI",
            "Điều 2. Một tiêu đề",
            "chia trên hai dòng",
        }
    ),
    frozenset({"Điều 2a. (được bãi bỏ)", "Điều 4. (được bãi bỏ)"}),
)


def build(
    text: str = PAGES, **changes: Any
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    return ingest.build(
        source(**changes), text, BOLD, "0" * 64, "2099-01-01T00:00:00+00:00"
    )


def test_every_article_is_in_pdf_order_and_child_anchors_use_their_own_page() -> None:
    doc, rows = build()
    nodes = {row["ref"]: row for row in rows}
    assert doc["articles_in_document"] == 3
    assert list(nodes) == [
        "DOC_1",
        "DOC_1/CI",
        "DOC_1/D1",
        "DOC_1/CI/M1",
        "DOC_1/D2",
        "DOC_1/D2/K1",
        "DOC_1/D2/K1/Pa",
        "DOC_1/D2/K1/Pb",
        "DOC_1/D2/K2",
        "DOC_1/D2a",
    ]
    assert nodes["DOC_1/D1"]["text"] == "Theo Điều 2. Nội dung."
    assert nodes["DOC_1/D2"]["parent"] == "DOC_1/CI/M1"
    assert nodes["DOC_1/D2"]["heading"] == "Một tiêu đề chia trên hai dòng"
    assert nodes["DOC_1/D2a"]["heading"] == "(được bãi bỏ)"
    assert nodes["DOC_1/D2a"]["text"] == "(được bãi bỏ)"
    point = nodes["DOC_1/D2/K1/Pb"]
    assert point["path"] == "Văn bản mẫu › Chương I › Mục 1 › Điều 2 › Khoản 1 › Điểm b"
    assert point["source_page"] == 2
    assert point["source_url"] == "https://example.invalid/doc.pdf#page=2"
    assert point["effective_from"] == "2099-06-01"
    assert point["text"] == "điểm b."
    assert nodes["DOC_1/D2"]["effective_from"] == "2099-09-01"
    assert nodes["DOC_1/D2/K2"]["effective_from"] == "2099-09-01"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (PAGES.replace("Số: 1/2099/X", "Số: 2/2099/X"), "is not in the text"),
        (PAGES.replace("Điều 2a.", "Điều 4."), "article order"),
        (PAGES.replace("2.3 Khoản", "2. Khoản"), "marker of footnote 3"),
        (PAGES.replace("3 Khoản này", "4 Khoản này"), "footnotes"),
    ],
)
def test_inconsistent_pdf_is_rejected(text: str, message: str) -> None:
    with pytest.raises(ingest.IngestError, match=message):
        build(text)
