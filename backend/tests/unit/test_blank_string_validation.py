from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.api.routes.cases import DecisionIn
from app.models import NewPassword
from ekyc.contracts.chatbot_api import (
    ChatFeedbackRequest,
    ChatRequest,
    ConversationRename,
)


@pytest.mark.parametrize("blank", ["", " ", "   ", "\t\n  "])
def test_required_api_fields_reject_whitespace_only(blank: str) -> None:
    with pytest.raises(ValidationError):
        DecisionIn(action="approve", reason_code=blank)

    with pytest.raises(ValidationError):
        ChatRequest(session_id="sess-1", query=blank)

    with pytest.raises(ValidationError):
        ChatRequest(session_id=blank, query="Tóm tắt cảnh báo hôm nay")

    with pytest.raises(ValidationError):
        ChatFeedbackRequest(message_id=blank, rating="up")

    with pytest.raises(ValidationError):
        ConversationRename(title=blank)

    with pytest.raises(ValidationError):
        NewPassword(token=blank, new_password="StrongPassword1")


def test_required_api_fields_strip_surrounding_whitespace() -> None:
    dec = DecisionIn(action="reject", reason_code="  FORGED_DOCUMENT  ")
    assert dec.reason_code == "FORGED_DOCUMENT"

    chat = ChatRequest(session_id="  sess-1  ", query="  Xin chào  ")
    assert chat.session_id == "sess-1"
    assert chat.query == "Xin chào"

    fb = ChatFeedbackRequest(message_id="  msg-1  ", rating="up")
    assert fb.message_id == "msg-1"

    rename = ConversationRename(title="  Cảnh báo ngày 08/09  ")
    assert rename.title == "Cảnh báo ngày 08/09"

    pw = NewPassword(token="  abc.def.ghi  ", new_password="StrongPassword1")
    assert pw.token == "abc.def.ghi"
