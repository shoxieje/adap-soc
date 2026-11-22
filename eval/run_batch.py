"""Run onboarding cases through the service layer with the Postgres checkpointer (L2 runner).

    uv run --directory backend python ../eval/run_batch.py --case-id c1 --case-id c2 --as-of 2026-11-22

The checkpoint tables come from the Alembic migrations (`alembic upgrade head`).
"""

import argparse
import json
import sys
from datetime import date
from typing import Any


def _postgres_uri(database_url: str) -> str:
    if database_url.startswith("postgresql+psycopg://"):
        return database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    if database_url.startswith(("postgresql://", "postgres://")):
        return database_url
    raise ValueError("DATABASE_URL must use PostgreSQL")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case-id", action="append", required=True, help="Case id to run (repeatable)"
    )
    parser.add_argument("--as-of", required=True, help="Capture date (YYYY-MM-DD)")
    parser.add_argument("--card-retakes", type=int, default=0)
    args = parser.parse_args()
    as_of = date.fromisoformat(args.as_of)

    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg import Connection
    from psycopg.rows import dict_row

    from app.core.config import settings
    from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
    from ekyc.eval.batch import run_batch
    from ekyc.service.onboarding import run_onboarding

    database_url = _postgres_uri(str(settings.DATABASE_URL))
    with Connection[dict[str, Any]].connect(
        database_url,
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
    ) as connection:
        saver = PostgresSaver(
            connection,
            serde=onboarding_checkpoint_serializer(),
        )
        outcomes = run_batch(
            args.case_id,
            as_of=as_of,
            card_retakes=args.card_retakes,
            run_case=run_onboarding,
            checkpointer=saver,
        )

    json.dump(
        [outcome.model_dump() for outcome in outcomes],
        sys.stdout,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
