from sqlmodel import Session, create_engine, func, select

from app.core.config import settings
from app.core.security import get_password_hash
from app.models import Role, User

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
        select(User).where(
            func.lower(User.email) == settings.FIRST_SUPERUSER.strip().lower()
        )
    ).first()
    if not user:
        user = User(
            email=settings.FIRST_SUPERUSER.strip().lower(),
            hashed_password=get_password_hash(settings.FIRST_SUPERUSER_PASSWORD),
            role=Role.reviewer,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
