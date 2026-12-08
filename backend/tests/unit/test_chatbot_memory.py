"""Unit tests for bounded assistant conversation memory."""

from ekyc.agent.assistant.memory import (
    MAX_ASSISTANT_CHARS,
    MAX_TURNS,
    MAX_USER_CHARS,
    ConversationMemory,
)
from ekyc.agent.llm import Message


def test_memory_keeps_at_most_max_turns_in_order() -> None:
    mem = ConversationMemory()
    for i in range(MAX_TURNS + 3):
        mem = mem.append(user_text=f"Q{i}", assistant_text=f"A{i}")
    assert len(mem.turns) == MAX_TURNS
    assert [t.user for t in mem.turns] == [f"Q{i}" for i in range(3, MAX_TURNS + 3)]
    assert mem.to_messages() == [
        msg
        for i in range(3, MAX_TURNS + 3)
        for msg in (
            Message(role="user", text=f"Q{i}"),
            Message(role="assistant", text=f"A{i}"),
        )
    ]


def test_memory_clips_long_turns_to_size_bounds() -> None:
    mem = ConversationMemory().append(
        user_text="u" * (MAX_USER_CHARS + 200),
        assistant_text="a" * (MAX_ASSISTANT_CHARS + 500),
    )
    assert len(mem.turns) == 1
    assert len(mem.turns[0].user) <= MAX_USER_CHARS
    assert len(mem.turns[0].assistant) <= MAX_ASSISTANT_CHARS


def test_memory_refuses_to_store_turns_with_pii() -> None:
    base = ConversationMemory().append(
        user_text="Ngày 2022-09-09 có bao nhiêu cảnh báo?",
        assistant_text="Ngày 2022-09-09 có 212 cảnh báo.",
    )
    same = base.append(
        user_text="Xem email specimen@example.invalid",
        assistant_text="Không thể cung cấp.",
    )
    assert same == base
    same_account = base.append(
        user_text="Khóa tài khoản 70/100428660",
        assistant_text="Không thể khóa.",
    )
    assert same_account == base


def test_from_context_round_trips_and_ignores_stale_or_invalid_shapes() -> None:
    mem = ConversationMemory().append(user_text="Xin chào", assistant_text="Chào bạn.")
    dumped = mem.model_dump(mode="json")
    assert ConversationMemory.from_context(dumped) == mem
    assert ConversationMemory.from_context({}) == ConversationMemory()
    assert ConversationMemory.from_context({"rule_id": "T1"}) == ConversationMemory()
    assert ConversationMemory.from_context({"turns": "bad"}) == ConversationMemory()
