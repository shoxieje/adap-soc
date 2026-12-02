from sqlmodel import Session, create_engine, select

from app import crud
from app.chatbot.legal_corpus import seed_legal_corpus
from app.core.config import settings
from app.models import Role, User, UserCreate

engine = create_engine(str(settings.DATABASE_URL), pool_pre_ping=True)


# make sure all SQLModel models are imported (app.models) before initializing DB
# otherwise, SQLModel might fail to initialize relationships properly
# for more details: https://github.com/fastapi/full-stack-fastapi-template/issues/28


def init_db(session: Session) -> None:
    # Tables should be created with Alembic migrations
    # But if you don't want to use migrations, create
    # the tables un-commenting the next lines
    # from sqlmodel import SQLModel

    # This works because the models are already imported and registered from app.models
    # SQLModel.metadata.create_all(engine)

    user = session.exec(
        select(User).where(User.email == settings.FIRST_SUPERUSER)
    ).first()
    if not user:
        user_in = UserCreate(
            email=settings.FIRST_SUPERUSER,
            password=settings.FIRST_SUPERUSER_PASSWORD,
            role=Role.reviewer,
            is_superuser=True,
        )
        user = crud.create_user(session=session, user_create=user_in)

    # the legal texts the copilot cites (data/manifests/legal-corpus-v1.json)
    seed_legal_corpus(session)
    session.commit()
