"""The legal corpus on Postgres: the migration, and the seed `init_db` runs at start."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect
from sqlmodel import Session, col, select

from app.chatbot.legal_corpus import load_corpus, seed_legal_corpus
from app.core.db import engine
from app.models import LegalArticle, LegalDocument

BACKEND = Path(__file__).resolve().parents[3]
BEFORE = "b4c5d6e7f809"  # the head this migration follows


def _count(db: Session, model: type[LegalArticle] | type[LegalDocument]) -> int:
    return db.exec(select(func.count()).select_from(model)).one()


def test_the_seed_is_the_corpus(db: Session) -> None:
    corpus = load_corpus()
    assert _count(db, LegalDocument) == len(corpus.documents) == 3
    assert _count(db, LegalArticle) == len(corpus.articles)
    stored = {a.ref: a for a in db.exec(select(LegalArticle)).all()}
    for row in corpus.articles:
        got = stored[row.ref]
        assert (got.doc_id, got.heading, got.text, got.effective_from) == (
            row.doc_id,
            row.heading,
            row.text,
            row.effective_from,
        )
    articles = db.exec(
        select(func.count())
        .select_from(LegalArticle)
        .where(col(LegalArticle.clause).is_(None))
    ).one()
    assert articles == 16


def test_every_article_has_its_document(db: Session) -> None:
    joined = db.exec(
        select(func.count())
        .select_from(LegalArticle)
        .join(LegalDocument, col(LegalDocument.doc_id) == col(LegalArticle.doc_id))
    ).one()
    assert joined == _count(db, LegalArticle)


def test_the_seed_runs_again_without_change(db: Session) -> None:
    before = _count(db, LegalArticle)
    seed_legal_corpus(db)
    db.commit()
    assert _count(db, LegalArticle) == before


def _alembic() -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "app" / "alembic"))
    return config


def test_the_migration_goes_down_and_up(db: Session) -> None:
    db.commit()
    db.close()
    command.downgrade(_alembic(), BEFORE)
    assert not {"legal_document", "legal_article"} & set(
        inspect(engine).get_table_names()
    )
    command.upgrade(_alembic(), "head")
    assert {"legal_document", "legal_article"} <= set(inspect(engine).get_table_names())
    seed_legal_corpus(db)
    db.commit()
    assert _count(db, LegalArticle) == len(load_corpus().articles)
