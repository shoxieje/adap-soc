"""CLI verifier for the Postgres audit hash chain (`make verify-audit`, S-15)."""

import argparse
import os
import sys
from pathlib import Path
from typing import Any

from psycopg import connect

from ekyc.audit.log import ChainBreak, verify_chain
from ekyc.contracts.audit import AuditEvent

_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


def _database_url(explicit: str | None) -> str:
    raw = explicit or os.environ.get("DATABASE_URL")
    if not raw and _ENV_FILE.is_file():
        for line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("DATABASE_URL="):
                raw = stripped.split("=", 1)[1].strip().strip("\"'")
                break
    if not raw:
        raise RuntimeError(
            "DATABASE_URL is not set and ../.env defines no DATABASE_URL"
        )
    return raw.replace("postgresql+psycopg://", "postgresql://", 1)


def verify_database(database_url: str) -> tuple[int, str | None, ChainBreak | None]:
    """Load `audit_event` + `audit_payload` and run `verify_chain`."""
    with connect(database_url) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT seq, at, actor, type, payload_ref, payload_hash, trace_id, prev_hash, hash "
            "FROM audit_event ORDER BY seq ASC"
        )
        rows = cur.fetchall()
        events = [
            AuditEvent(
                seq=r[0],
                at=r[1],
                actor=r[2],
                type=r[3],
                payload_ref=r[4],
                payload_hash=r[5],
                trace_id=r[6],
                prev_hash=r[7],
                hash=r[8],
            )
            for r in rows
        ]
        cur.execute("SELECT payload_ref, payload FROM audit_payload")
        payloads: dict[str, dict[str, Any] | None] = dict(cur.fetchall())
    broken = verify_chain(events, payloads)
    head = events[-1].hash if events else None
    return len(events), head, broken


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify the audit hash chain in Postgres."
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help="Postgres URL (default: $DATABASE_URL or ../.env)",
    )
    args = parser.parse_args(argv)
    url = _database_url(args.database_url)
    count, head, broken = verify_database(url)
    if broken is not None:
        sys.stderr.write(
            f"verify-audit: BROKEN at seq={broken.seq} ({broken.reason})\n"
        )
        return 1
    if count == 0:
        sys.stdout.write("verify-audit: OK (0 events; empty chain)\n")
    else:
        sys.stdout.write(f"verify-audit: OK ({count} events, head={head})\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
