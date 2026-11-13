"""Roles: applicant and reviewer; an admin is a reviewer with `is_superuser` (D-037)."""

import pytest
from fastapi import HTTPException

from app.api.deps import get_current_reviewer
from app.models import Role, User


def _user(role: Role, *, superuser: bool = False) -> User:
    return User(
        email="someone@example.com",
        hashed_password="x",
        role=role,
        is_superuser=superuser,
    )


def test_a_new_user_is_an_applicant() -> None:
    assert User(email="a@example.com", hashed_password="x").role is Role.applicant


def test_the_reviewer_check_lets_a_reviewer_through() -> None:
    reviewer = _user(Role.reviewer)
    assert get_current_reviewer(reviewer) is reviewer


def test_the_reviewer_check_rejects_an_applicant() -> None:
    with pytest.raises(HTTPException) as e:
        get_current_reviewer(_user(Role.applicant))
    assert e.value.status_code == 403


def test_the_superuser_flag_alone_does_not_make_a_reviewer() -> None:
    with pytest.raises(HTTPException):
        get_current_reviewer(_user(Role.applicant, superuser=True))
