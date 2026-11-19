import uuid
from datetime import date

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import connect
from psycopg.rows import dict_row

from app.core.config import settings
from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.contracts.decision import Decision
from ekyc.service import run_onboarding

AS_OF = date(2026, 11, 18)


def test_postgres_checkpointer_persists_onboarding_state() -> None:
    thread_id = f"onboarding-test-{uuid.uuid4()}"
    database_url = str(settings.DATABASE_URL).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    with connect(
        database_url,
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
    ) as connection:
        saver = PostgresSaver(
            connection,
            serde=onboarding_checkpoint_serializer(),
        )
        saver.setup()
        try:
            result = run_onboarding(
                thread_id, as_of=AS_OF, card_retakes=0, checkpointer=saver
            )
            checkpoint = saver.get_tuple({"configurable": {"thread_id": thread_id}})
            assert isinstance(result, Decision)
            assert result.outcome == "AMBER"
            assert checkpoint is not None
        finally:
            saver.delete_thread(thread_id)
