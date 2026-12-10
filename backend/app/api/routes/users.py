import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import col, func, select

from app import crud
from app.api.deps import (
    ApplicantUser,
    CurrentUser,
    SessionDep,
    get_current_reviewer,
)
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.api.routes.captures import StoreDep
from app.core.config import settings
from app.core.email_validation import EmailValidationError, validate_email_address
from app.core.rate_limit import auth_limiter, client_ip
from app.core.security import get_password_hash, verify_password
from app.models import (
    Message,
    OnboardingSession,
    Role,
    UpdatePassword,
    User,
    UserCreate,
    UserPublic,
    UserRegister,
    UsersPublic,
    UserUpdate,
    UserUpdateMe,
)
from app.onboarding import SUBMITTED
from app.privacy import (
    LegalHoldError,
    SessionInProgressError,
    delete_blobs,
    erase_and_delete_user,
    erase_onboarding,
    has_verified_session,
)
from app.utils import (
    generate_new_account_email,
    generate_password_reset_token,
    send_email,
)

router = APIRouter(prefix="/users", tags=["users"])


class ErasePublic(BaseModel):
    erased: int


def _check_email_deliverability(email: str) -> None:
    if not settings.VERIFY_EMAIL_MX:
        return
    try:
        validate_email_address(email, check_deliverability=True)
    except EmailValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/",
    dependencies=[Depends(get_current_reviewer)],
    response_model=UsersPublic,
)
def read_users(session: SessionDep, skip: int = 0, limit: int = 100) -> Any:
    """
    Retrieve users.
    """

    count_statement = select(func.count()).select_from(User)
    count = session.exec(count_statement).one()

    statement = (
        select(User).order_by(col(User.created_at).desc()).offset(skip).limit(limit)
    )
    users = session.exec(statement).all()

    users_public = [UserPublic.model_validate(user) for user in users]
    return UsersPublic(data=users_public, count=count)


@router.post(
    "/", dependencies=[Depends(get_current_reviewer)], response_model=UserPublic
)
def create_user(*, session: SessionDep, user_in: UserCreate) -> Any:
    """
    Create new user.
    """
    _check_email_deliverability(user_in.email)
    user = crud.get_user_by_email(session=session, email=user_in.email)
    if user:
        raise HTTPException(
            status_code=400,
            detail="The user with this email already exists in the system.",
        )

    user = crud.create_user(session=session, user_create=user_in)
    if settings.emails_enabled and user.email:
        setup_token = generate_password_reset_token(
            email=user.email, hashed_password=user.hashed_password
        )
        email_data = generate_new_account_email(
            email_to=user.email, username=user.email, setup_token=setup_token
        )
        send_email(
            email_to=user.email,
            subject=email_data.subject,
            html_content=email_data.html_content,
        )
    return user


@router.patch("/me", response_model=UserPublic)
def update_user_me(
    *, session: SessionDep, user_in: UserUpdateMe, current_user: CurrentUser
) -> Any:
    """
    Update own user profile (full name only; login email cannot be changed here).
    """
    user_data = user_in.model_dump(exclude_unset=True)
    current_user.sqlmodel_update(user_data)
    session.add(current_user)
    session.commit()
    session.refresh(current_user)
    return current_user


@router.patch("/me/password", response_model=Message)
def update_password_me(
    *, session: SessionDep, body: UpdatePassword, current_user: CurrentUser
) -> Any:
    """
    Update own password.
    """
    verified, _ = verify_password(body.current_password, current_user.hashed_password)
    if not verified:
        raise HTTPException(status_code=400, detail="Incorrect password")
    if body.current_password == body.new_password:
        raise HTTPException(
            status_code=400, detail="New password cannot be the same as the current one"
        )
    hashed_password = get_password_hash(body.new_password)
    current_user.hashed_password = hashed_password
    session.add(current_user)
    session.commit()
    return Message(message="Password updated successfully")


@router.get("/me", response_model=UserPublic)
def read_user_me(current_user: CurrentUser) -> Any:
    """
    Get current user.
    """
    return current_user


def _delete_account(
    session: SessionDep,
    user_id: uuid.UUID,
    *,
    actor: str,
    store: StoreDep,
) -> None:
    try:
        deleted = erase_and_delete_user(session, user_id, actor=actor, store=store)
    except LegalHoldError as exc:
        raise HTTPException(status_code=409, detail={"code": "LEGAL_HOLD"}) from exc
    except SessionInProgressError as exc:
        raise HTTPException(
            status_code=409, detail={"code": "SESSION_IN_PROGRESS"}
        ) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="User not found")


@router.delete("/me", response_model=Message)
def delete_user_me(
    session: SessionDep, current_user: CurrentUser, store: StoreDep
) -> Any:
    """
    Delete own user after enforcing the 5-year AML legal hold, erasing all onboarding
    data and encrypted image-store blobs, and recording an audit event.
    """
    if current_user.role is Role.reviewer:
        raise HTTPException(
            status_code=403, detail="Staff accounts are not deleted by their owner"
        )
    _delete_account(
        session,
        current_user.id,
        actor=f"applicant:{current_user.id}",
        store=store,
    )
    return Message(message="User deleted successfully")


@router.post("/me/erase", response_model=ErasePublic)
def erase_me(
    session: SessionDep,
    applicant: ApplicantUser,
    store: StoreDep,
    key: IdempotencyKey,
) -> Any:
    """Erase every non-verified onboarding session of the applicant (PDPA), skipping
    sessions in status `submitted` while the checks worker owns them (a later request
    or the retention job erases them). 409 LEGAL_HOLD when the applicant has a verified
    session (5-year AML record)."""
    pending_blobs: list[str] = []

    def work() -> ErasePublic:
        session.exec(
            select(User.id)
            .where(User.id == applicant.id)
            .with_for_update(key_share=True)
        )
        if has_verified_session(session, applicant.id):
            raise HTTPException(status_code=409, detail={"code": "LEGAL_HOLD"})
        case_ids = list(
            session.exec(
                select(OnboardingSession.case_id).where(
                    OnboardingSession.owner_id == applicant.id,
                    OnboardingSession.status != SUBMITTED,
                )
            ).all()
        )
        erased = sum(
            1
            for cid in case_ids
            if erase_onboarding(
                session, cid, "request", store=store, pending_blobs=pending_blobs
            )
        )
        return ErasePublic(erased=erased)

    result = once(
        session,
        owner_id=applicant.id,
        scope="users.erase",
        key=key,
        request=request_hash(str(applicant.id)),
        work=work,
    )
    delete_blobs(store, pending_blobs)
    return result


@router.post("/signup", response_model=UserPublic)
def register_user(request: Request, session: SessionDep, user_in: UserRegister) -> Any:
    """
    Create new user without the need to be logged in.
    """
    auth_limiter.check_signup(client_ip(request))
    _check_email_deliverability(user_in.email)
    user = crud.get_user_by_email(session=session, email=user_in.email)
    if user:
        raise HTTPException(
            status_code=400,
            detail="The user with this email already exists in the system",
        )
    user_create = UserCreate.model_validate(user_in)
    user = crud.create_user(session=session, user_create=user_create)
    return user


@router.get("/{user_id}", response_model=UserPublic)
def read_user_by_id(
    user_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> Any:
    """
    Get a specific user by id.
    """
    user = session.get(User, user_id)
    if user == current_user:
        return user
    if current_user.role is not Role.reviewer:
        raise HTTPException(
            status_code=403,
            detail="The user doesn't have enough privileges",
        )
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.patch(
    "/{user_id}",
    dependencies=[Depends(get_current_reviewer)],
    response_model=UserPublic,
)
def update_user(
    *,
    session: SessionDep,
    user_id: uuid.UUID,
    user_in: UserUpdate,
) -> Any:
    """
    Update a user.
    """

    db_user = session.get(User, user_id)
    if not db_user:
        raise HTTPException(
            status_code=404,
            detail="The user with this id does not exist in the system",
        )
    if user_in.email:
        _check_email_deliverability(user_in.email)
        existing_user = crud.get_user_by_email(session=session, email=user_in.email)
        if existing_user and existing_user.id != user_id:
            raise HTTPException(
                status_code=409, detail="User with this email already exists"
            )
    db_user = crud.update_user(session=session, db_user=db_user, user_in=user_in)
    return db_user


@router.delete("/{user_id}", dependencies=[Depends(get_current_reviewer)])
def delete_user(
    session: SessionDep,
    current_user: CurrentUser,
    store: StoreDep,
    user_id: uuid.UUID,
) -> Message:
    """
    Delete a user after enforcing the 5-year AML legal hold and erasing image-store blobs.
    """
    if user_id == current_user.id:
        raise HTTPException(
            status_code=403, detail="Staff accounts are not deleted by their owner"
        )
    _delete_account(
        session,
        user_id,
        actor=f"reviewer:{current_user.id}",
        store=store,
    )
    return Message(message="User deleted successfully")
