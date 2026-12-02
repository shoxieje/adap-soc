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


def test_every_article_from_the_three_sources_is_present() -> None:
    corpus = load_corpus()
    expected = {
        "LPCRT_2022": [
            *(str(n) for n in range(1, 34)),
            "33a",
            *(str(n) for n in range(34, 49)),
            "48a",
            *(str(n) for n in range(49, 67)),
        ],
        "TT27_2025": [str(n) for n in range(1, 14)],
        "QD11_2023": ["1", "2", "3", "4"],
    }
    for doc, numbers in expected.items():
        assert [
            node.ref
            for node in corpus.nodes
            if node.doc_id == doc and node.kind == "article"
        ] == [f"{doc}/D{number}" for number in numbers]


def test_the_documents_carry_their_official_source() -> None:
    for doc in load_corpus().documents:
        assert doc.url.startswith("https://") and "chinhphu.vn" in doc.url
        assert len(doc.source_sha256) == 64
        assert doc.retrieved_at.tzinfo is not None


def test_article_28_is_the_banking_signs() -> None:
    rows = {r.ref: r for r in load_corpus().nodes}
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
    raw["nodes"].append(raw["nodes"][0])
    with pytest.raises(ValidationError, match="duplicate ref"):
        LegalCorpus.model_validate(raw)


def test_an_article_of_no_document_is_refused() -> None:
    raw = _corpus()
    raw["nodes"][0]["doc_id"] = "NOPE"
    with pytest.raises(ValidationError, match="unknown document"):
        LegalCorpus.model_validate(raw)


def test_nodes_with_missing_parents_or_reversed_order_are_rejected() -> None:
    raw = _corpus()
    rows = raw["nodes"]
    first = next(i for i, row in enumerate(rows) if row["ref"] == "LPCRT_2022/D1")
    rows[first]["parent"] = "LPCRT_2022/CM"
    with pytest.raises(ValidationError, match="parent missing or out of order"):
        LegalCorpus.model_validate(raw)
    raw = _corpus()
    rows = raw["nodes"]
    rows[first], rows[first + 1] = rows[first + 1], rows[first]
    with pytest.raises(ValidationError, match="parent missing or out of order"):
        LegalCorpus.model_validate(raw)


def test_the_corpus_is_in_the_image() -> None:
    """`backend/Dockerfile` copies `data/manifests/`, where the seed reads it."""
    assert CORPUS.parent.name == "manifests"
    assert "COPY ./data/manifests" in (BACKEND / "Dockerfile").read_text()


def test_alembic_has_one_head() -> None:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "app" / "alembic"))
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1
