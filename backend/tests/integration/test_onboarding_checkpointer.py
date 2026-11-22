"""The onboarding graph's case memory on real Postgres: tables from the migrations, the state
kept under the case id."""

import uuid
from datetime import date

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import connect
from psycopg.rows import dict_row

from app.core.config import settings
from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.contracts.decision import Decision
from ekyc.service.onboarding import run_onboarding


def test_the_postgres_checkpointer_keeps_the_case_state() -> None:
    case_id = f"case-{uuid.uuid4().hex[:8]}"
    url = str(settings.DATABASE_URL).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    with connect(url, autocommit=True, prepare_threshold=0, row_factory=dict_row) as c:
        saver = PostgresSaver(c, serde=onboarding_checkpoint_serializer())
        try:
            result = run_onboarding(
                case_id, as_of=date(2026, 11, 18), card_retakes=0, checkpointer=saver
            )
            assert isinstance(result, Decision) and result.outcome == "AMBER"
            assert saver.get_tuple({"configurable": {"thread_id": case_id}})
        finally:
            saver.delete_thread(case_id)
