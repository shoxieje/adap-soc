from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel import func, select

from app import crud
from app.api.deps import CurrentUser, SessionDep, get_current_reviewer
from app.core import security
from app.core.config import settings
from app.core.rate_limit import auth_limiter, client_ip
from app.models import (
    Message,
    NewPassword,
    PasswordRecoveryRequest,
    Token,
    User,
    UserPublic,
    UserUpdate,
)
from app.utils import (
    generate_password_reset_token,
    generate_reset_password_email,
    send_email,
    verify_password_reset_token,
    verify_password_reset_token_for_user,
)

router = APIRouter(tags=["login"])


@router.post("/login/access-token")
def login_access_token(
    request: Request,
    session: SessionDep,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
) -> Token:
    """
    OAuth2 compatible token login, get an access token for future requests
    """
    ip = client_ip(request)
    auth_limiter.check_login(ip, form_data.username)
    user = crud.authenticate(
        session=session, email=form_data.username, password=form_data.password
    )
    if not user:
        auth_limiter.record_login_failure(ip, form_data.username)
        raise HTTPException(status_code=400, detail="Incorrect email or password")
    elif not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    auth_limiter.record_login_success(ip, form_data.username)
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return Token(
        access_token=security.create_access_token(
            user.id, expires_delta=access_token_expires
        )
    )


@router.post("/login/test-token", response_model=UserPublic)
def test_token(current_user: CurrentUser) -> Any:
    """
    Test access token
    """
    return current_user


@router.post("/password-recovery")
def recover_password(
    request: Request, session: SessionDep, body: PasswordRecoveryRequest
) -> Message:
    """
    Password Recovery
    """
    auth_limiter.check_password_recovery(client_ip(request), body.email)
    user = crud.get_user_by_email(session=session, email=body.email)

    # Always return the same response to prevent email enumeration attacks
    # Only send email if user actually exists
    if user:
        password_reset_token = generate_password_reset_token(
            email=user.email, hashed_password=user.hashed_password
        )
        email_data = generate_reset_password_email(
            email_to=user.email, email=user.email, token=password_reset_token
        )
        send_email(
            email_to=user.email,
            subject=email_data.subject,
            html_content=email_data.html_content,
        )
    return Message(
        message="If that email is registered, we sent a password recovery link"
    )


@router.post("/reset-password/")
def reset_password(request: Request, session: SessionDep, body: NewPassword) -> Message:
    """
    Reset password
    """
    auth_limiter.check_reset_password(client_ip(request))
    claims = verify_password_reset_token(token=body.token)
    if claims is None:
        raise HTTPException(status_code=400, detail="Invalid token")
    user = session.exec(
        select(User)
        .where(func.lower(User.email) == claims.email.strip().lower())
        .with_for_update()
    ).first()
    if not user or not verify_password_reset_token_for_user(
        body.token, email=user.email, hashed_password=user.hashed_password
    ):
        # Don't reveal whether the user doesn't exist or the token was already used
        raise HTTPException(status_code=400, detail="Invalid token")
    elif not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    user_in_update = UserUpdate(password=body.new_password)
    crud.update_user(
        session=session,
        db_user=user,
        user_in=user_in_update,
    )
    auth_limiter.record_login_success(client_ip(request), user.email)
    return Message(message="Password updated successfully")


@router.post(
    "/password-recovery-html-content",
    dependencies=[Depends(get_current_reviewer)],
    response_class=HTMLResponse,
)
def recover_password_html_content(
    body: PasswordRecoveryRequest, session: SessionDep
) -> Any:
    """
    HTML Content for Password Recovery
    """
    user = crud.get_user_by_email(session=session, email=body.email)

    if not user:
        raise HTTPException(
            status_code=404,
            detail="The user with this username does not exist in the system.",
        )
    password_reset_token = generate_password_reset_token(
        email=user.email, hashed_password=user.hashed_password
    )
    email_data = generate_reset_password_email(
        email_to=user.email, email=user.email, token=password_reset_token
    )

    return HTMLResponse(
        content=email_data.html_content, headers={"subject:": email_data.subject}
    )
