"""#9's face index in the app: the search and the enrolment run under the lock, in one
transaction, and a failure leaves nothing committed and no transaction open."""

from typing import Any

import numpy as np
import pytest

import app.face_index as face_index
from app.face_index import LockedFaceIndex
from ekyc.checks.person.duplicate import Neighbour


class _Session:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def __enter__(self) -> _Session:
        self.events.append("open")
        return self

    def __exit__(self, *_exc: object) -> None:
        self.events.append("close")  # closing rolls back what was not committed

    def commit(self) -> None:
        self.events.append("commit")


def _index(
    monkeypatch: pytest.MonkeyPatch, events: list[str], *, enrol_fails: bool = False
) -> LockedFaceIndex:
    monkeypatch.setattr(face_index, "lock_face_index", lambda _s: events.append("lock"))

    def nearest(_self: Any, _emb: np.ndarray, **kw: Any) -> Neighbour:
        events.append(f"search:exclude={kw['exclude_case']}")
        return Neighbour(case_id="case-a", cosine=0.9)

    def enrol(_self: Any, _emb: np.ndarray, **kw: Any) -> None:
        if enrol_fails:
            raise RuntimeError("enrol failed")
        events.append(f"enrol:{kw['case_id']}")

    monkeypatch.setattr(face_index.SqlFaceIndex, "nearest", nearest)
    monkeypatch.setattr(face_index.SqlFaceIndex, "enrol", enrol)
    return LockedFaceIndex(
        lambda: _Session(events),  # type: ignore[arg-type, return-value]
        owner_id=None,
        source="app",
        key="k",
    )


def _call(index: LockedFaceIndex) -> Neighbour | None:
    return index.search_and_enrol(
        np.ones(512),
        model_version="m",
        case_id="case-b",
        capture_id="cap-b",
        id_number=None,
    )


def test_the_search_and_its_enrolment_commit_together_under_the_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    near = _call(_index(monkeypatch, events))
    assert near == Neighbour(case_id="case-a", cosine=0.9)
    assert events == [
        "open",
        "lock",
        "search:exclude=case-b",
        "enrol:case-b",
        "commit",
        "close",
    ]


def test_a_failed_enrolment_commits_nothing_and_closes_the_transaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    with pytest.raises(RuntimeError, match="enrol failed"):
        _call(_index(monkeypatch, events, enrol_fails=True))
    assert events == ["open", "lock", "search:exclude=case-b", "close"]
