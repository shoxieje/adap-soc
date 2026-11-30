"""`data/manifests/legal-corpus-v1.json` as `app.chatbot.legal_corpus` reads it, and the
migrations it seeds into. No database."""

from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import ValidationError

from app.chatbot.legal_corpus import CORPUS, LegalCorpus, load_corpus

BACKEND = Path(__file__).resolve().parents[2]
ASKED = {
    *(f"LPCRT_2022/D{n}" for n in (*range(25, 34), "33a")),
    "TT27_2025/D7",
    "TT27_2025/D9",
    *(f"QD11_2023/D{n}" for n in range(1, 5)),
}


def test_the_corpus_has_the_asked_articles_and_nothing_else() -> None:
    corpus = load_corpus()
    assert {r.ref for r in corpus.articles if r.clause is None} == ASKED
    assert {d.doc_id for d in corpus.documents} == {
        "LPCRT_2022",
        "TT27_2025",
        "QD11_2023",
    }


def test_every_row_has_a_document_a_heading_and_a_text() -> None:
    corpus = load_corpus()
    docs = {d.doc_id for d in corpus.documents}
    for row in corpus.articles:
        assert row.doc_id in docs
        assert row.heading and row.text, row.ref


def test_a_ref_names_its_place() -> None:
    for row in load_corpus().articles:
        ref = f"{row.doc_id}/D{row.article}"
        if row.clause is not None:
            ref += f"/K{row.clause}"
        if row.point is not None:
            ref += f"/P{'dd' if row.point == 'đ' else row.point}"
        assert row.ref == ref


def test_the_documents_carry_their_official_source() -> None:
    for doc in load_corpus().documents:
        assert doc.url.startswith("https://") and "chinhphu.vn" in doc.url
        assert len(doc.source_sha256) == 64
        assert doc.retrieved_at.tzinfo is not None


def test_article_28_is_the_banking_signs() -> None:
    rows = {r.ref: r for r in load_corpus().articles}
    d28 = rows["LPCRT_2022/D28"]
    assert d28.heading == "Dấu hiệu đáng ngờ trong lĩnh vực ngân hàng"
    assert rows["LPCRT_2022/D28/K2"].text.startswith(
        "Các giao dịch chuyển tiền có giá trị nhỏ từ nhiều tài khoản khác nhau"
    )
    assert "LPCRT_2022/D28/K14" in rows


def _corpus(**change: Any) -> dict[str, Any]:
    raw = load_corpus().model_dump(mode="json")
    raw.update(change)
    return raw


def test_a_ref_twice_is_refused() -> None:
    raw = _corpus()
    raw["articles"].append(raw["articles"][0])
    with pytest.raises(ValidationError, match="twice"):
        LegalCorpus.model_validate(raw)


def test_an_article_of_no_document_is_refused() -> None:
    raw = _corpus()
    raw["articles"][0]["doc_id"] = "NOPE"
    with pytest.raises(ValidationError, match="no document"):
        LegalCorpus.model_validate(raw)


def test_the_corpus_is_in_the_image() -> None:
    """`backend/Dockerfile` copies `data/manifests/`, where the seed reads it."""
    assert CORPUS.parent.name == "manifests"
    assert "COPY ./data/manifests" in (BACKEND / "Dockerfile").read_text()


def test_alembic_has_one_head() -> None:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "app" / "alembic"))
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1
