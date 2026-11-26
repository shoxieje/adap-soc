from collections.abc import Generator
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from pydantic import ValidationError
from sqlmodel import Session

from app.core import security
from app.core.config import settings
from app.core.db import engine
from app.models import Role, TokenPayload, User

reusable_oauth2 = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/login/access-token"
)


def get_db() -> Generator[Session]:
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_db)]
TokenDep = Annotated[str, Depends(reusable_oauth2)]


def get_current_user(session: SessionDep, token: TokenDep) -> User:
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[security.ALGORITHM]
        )
        token_data = TokenPayload(**payload)
    except InvalidTokenError, ValidationError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not validate credentials",
        )
    user = session.get(User, token_data.sub)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_current_active_superuser(current_user: CurrentUser) -> User:
    if not current_user.is_superuser:
        raise HTTPException(
            status_code=403, detail="The user doesn't have enough privileges"
        )
    return current_user


def get_current_reviewer(current_user: CurrentUser) -> User:
    """Staff endpoints (review queue, decisions, alerts) take `ReviewerUser`."""
    if current_user.role is not Role.reviewer:
        raise HTTPException(status_code=403, detail="Reviewers only")
    return current_user


ReviewerUser = Annotated[User, Depends(get_current_reviewer)]


def get_current_admin(reviewer: ReviewerUser) -> User:
    """Admin endpoints (user admin, pipeline orchestration) take `AdminUser`."""
    if not reviewer.is_superuser:
        raise HTTPException(status_code=403, detail="Admins only")
    return reviewer


AdminUser = Annotated[User, Depends(get_current_admin)]


def get_current_applicant(current_user: CurrentUser) -> User:
    """Onboarding endpoints (captures) take `ApplicantUser`."""
    if current_user.role is not Role.applicant:
        raise HTTPException(status_code=403, detail="Applicants only")
    return current_user


ApplicantUser = Annotated[User, Depends(get_current_applicant)]
