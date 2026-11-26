"""Load the demo bank from IBM AML HI-Small: every account in the file becomes a bank account,
and the file's transactions up to the last replay day become its history.

    uv run python -m app.demo_bank --csv ../data/raw/ibm-aml/HI-Small_Trans.csv

- **Dynamic N - K binding.** Any non-demo customer who already passed onboarding in Stage 1
  (holding a provisional `ONB/...` account) is dynamically bound to a real dataset account
  (alternating Day-1 laundering senders and clean accounts, with short readable histories).
  A small spare buffer (`SPARE`) is kept for post-populate onboardings; the remaining `N - K`
  dataset accounts become background customers (`demo000001@example.com` onwards, password
  `pass12345`, `created_at` set to 2022-09-01 so Stage 1 / live users stay at the top).
- **Transactions.** Every row up to the last replay day (10 Sep), `txn_id` = the row index as
  the replay counts it. The laundering label is read only to choose the demo-bound accounts and
  is never stored.

Bulk loads go through COPY with the indexes dropped and built again after. `--replace`
empties the background bank first while preserving Stage 1 / live onboarded accounts.
"""

import argparse
import io
import json
import logging
import random
import time
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import psycopg
from psycopg import sql

from app.core.config import settings
from app.core.security import get_password_hash
from ekyc.risk.aml.data import load_manifest
from ekyc.risk.replay.clock import REPLAY_DAYS

log = logging.getLogger("demo_bank")

PASSWORD = "pass12345"
EMAIL = "demo{:06d}@example.com"
SPARE = 20
KEPT_MAX_TXNS = 40
SEED = 163
BACKGROUND_CREATED_AT = "2022-09-01T00:00:00+00:00"

COLUMNS = [
    "at",
    "from_bank",
    "from_acc",
    "to_bank",
    "to_acc",
    "amount_received",
    "receiving_currency",
    "amount_paid",
    "payment_currency",
    "payment_format",
    "is_laundering",
]
TXN_INDEXES = {
    "ix_bank_transaction_at": "(at)",
    "ix_bank_transaction_from_at": "(from_account, at)",
    "ix_bank_transaction_to_at": "(to_account, at)",
}

# Common Vietnamese family, middle and given names; family names roughly by frequency.
FAMILY = (
    ["Nguyễn"] * 38
    + ["Trần"] * 11
    + ["Lê"] * 9
    + ["Phạm"] * 7
    + ["Hoàng", "Huỳnh"] * 3
    + ["Phan"] * 4
    + ["Vũ", "Võ"] * 2
    + ["Đặng", "Bùi", "Đỗ", "Hồ", "Ngô", "Dương", "Lý", "Đinh", "Trương", "Mai"]
)
MALE = (
    ["Văn", "Hữu", "Đức", "Minh", "Quốc", "Gia", "Thành", "Công"],
    ["An", "Bình", "Cường", "Dũng", "Duy", "Hải", "Hiếu", "Hoàng", "Hùng", "Huy",
     "Khang", "Khánh", "Long", "Nam", "Phong", "Phúc", "Quang", "Sơn", "Tâm", "Thắng",
     "Thịnh", "Toàn", "Trung", "Tuấn", "Việt", "Vinh"],
)  # fmt: skip
FEMALE = (
    ["Thị", "Ngọc", "Thu", "Thanh", "Bảo", "Minh", "Phương", "Kim"],
    ["Anh", "Chi", "Dung", "Giang", "Hà", "Hạnh", "Hằng", "Hiền", "Hoa", "Hương",
     "Lan", "Linh", "Mai", "My", "Nga", "Ngân", "Nhung", "Oanh", "Phương", "Quyên",
     "Tâm", "Thảo", "Trang", "Trinh", "Uyên", "Vy", "Yến"],
)  # fmt: skip


def names(n: int, seed: int = SEED) -> list[str]:
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        middle, given = MALE if rng.random() < 0.5 else FEMALE
        out.append(f"{rng.choice(FAMILY)} {rng.choice(middle)} {rng.choice(given)}")
    return out


def read(csv: Path) -> pd.DataFrame:
    df = pd.read_csv(
        csv,
        header=0,
        names=COLUMNS,
        dtype={  # type: ignore[arg-type]
            "from_bank": str,
            "from_acc": str,
            "to_bank": str,
            "to_acc": str,
            "amount_received": str,
            "amount_paid": str,
            "receiving_currency": "category",
            "payment_currency": "category",
            "payment_format": "category",
            "is_laundering": "int8",
        },
    )
    df["at"] = pd.to_datetime(df["at"], format="%Y/%m/%d %H:%M")
    df["from_account"] = df.pop("from_bank") + "/" + df.pop("from_acc")
    df["to_account"] = df.pop("to_bank") + "/" + df.pop("to_acc")
    return df


def pick_demo_accounts(
    df: pd.DataFrame, count: int, *, exclude: set[str] | None = None
) -> list[str]:
    """Pick `count` distinct dataset accounts not in `exclude`, alternating Day-1 laundering
    senders and clean accounts (prioritising short histories <= `KEPT_MAX_TXNS`)."""
    if count <= 0:
        return []
    excluded = exclude or set()
    sides = pd.concat(
        [
            df[["from_account", "is_laundering"]].set_axis(["acc", "l"], axis=1),
            df[["to_account", "is_laundering"]].set_axis(["acc", "l"], axis=1),
        ]
    )
    per = sides.groupby("acc")["l"].agg(["size", "sum"])
    if excluded:
        per = per[~per.index.isin(excluded)]
    first = (
        set(
            df[(df["at"].dt.date == REPLAY_DAYS[0]) & (df["is_laundering"] == 1)][
                "from_account"
            ].unique()
        )
        - excluded
    )

    rng = random.Random(SEED)

    def _shuffled(items: Iterable[str]) -> list[str]:
        pool = sorted(items)
        rng.shuffle(pool)
        return pool

    dirty_short = _shuffled(first & set(per[per["size"] <= KEPT_MAX_TXNS].index))
    dirty_day1_rest = _shuffled(first - set(dirty_short))
    dirty_other = _shuffled(set(per[per["sum"] > 0].index) - first)
    dirty_pool = dirty_short + dirty_day1_rest + dirty_other

    clean_idx = per[per["sum"] == 0]
    clean_short = _shuffled(
        clean_idx[
            (clean_idx["size"] >= 10) & (clean_idx["size"] <= KEPT_MAX_TXNS)
        ].index
    )
    clean_rest = _shuffled(set(clean_idx.index) - set(clean_short))
    clean_pool = clean_short + clean_rest

    used_in_tiers = set(dirty_pool) | set(clean_pool)
    fallback_pool = _shuffled(set(per.index) - used_in_tiers)

    out: list[str] = []
    seen: set[str] = set()
    i = 0
    while len(out) < count:
        primary = dirty_pool if i % 2 == 0 else clean_pool
        secondary = clean_pool if i % 2 == 0 else dirty_pool
        pick = None
        for pool in (primary, secondary, fallback_pool):
            while pool:
                cand = pool.pop(0)
                if cand not in seen:
                    pick = cand
                    break
            if pick is not None:
                break
        if pick is None:
            break
        seen.add(pick)
        out.append(pick)
        i += 1
    return out


def _copy(
    cur: psycopg.Cursor, table: str, cols: list[str], frame: pd.DataFrame
) -> None:
    buf = io.StringIO()
    frame.to_csv(buf, index=False, header=False)
    buf.seek(0)
    with cur.copy(
        sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT csv)").format(
            sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, cols))
        )
    ) as copy:
        while chunk := buf.read(1 << 20):
            copy.write(chunk)


def _exec(cur: psycopg.Cursor, statements: Iterable[str]) -> None:
    for s in statements:
        cur.execute(s.encode())


def _conninfo() -> str:
    return str(settings.DATABASE_URL).replace("postgresql+psycopg://", "postgresql://")


def _update_ingest(conninfo: str, run_id: str | None, **fields: Any) -> None:
    if run_id is None or not fields:
        return
    cols = list(fields.keys())
    params: list[Any] = [
        json.dumps(fields[c]) if c == "day_stats" else fields[c] for c in cols
    ]
    params.append(run_id)
    assignments = sql.SQL(", ").join(
        sql.SQL("{} = %s").format(sql.Identifier(c)) for c in cols
    )
    query = sql.SQL("UPDATE bank_ingest_run SET {} WHERE run_id = %s").format(
        assignments
    )
    with psycopg.connect(conninfo, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(query, params)


def _day_stats(txns: pd.DataFrame) -> list[dict[str, Any]]:
    manifest = load_manifest()
    parts = manifest["parts"]
    counts = txns["at"].dt.floor("D").value_counts().sort_index()
    out: list[dict[str, Any]] = []
    for day_ts, cnt in counts.items():
        day_iso = pd.Timestamp(day_ts).date().isoformat()
        part = "unknown"
        for name in ("train", "val", "test"):
            p = parts[name]
            if pd.Timestamp(p["start"]) <= day_ts < pd.Timestamp(p["end"]):
                part = name
                break
        out.append({"day": day_iso, "rows": int(cnt), "part": part})
    return out


def populate_bank(
    csv: Path, *, replace: bool = False, run_id: str | None = None
) -> dict[str, Any]:
    """Ingest `HI-Small_Trans.csv`, bind all existing non-demo onboarded accounts dynamically,
    fill remaining N - K accounts as background users, and load transactions."""
    started = time.monotonic()
    conninfo = _conninfo()
    try:
        _update_ingest(conninfo, run_id, status="running", stage="reading_csv")
        with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM bank_transaction")
            row = cur.fetchone()
            loaded_txns = row[0] if row else 0
            if loaded_txns and not replace:
                cur.execute("SELECT count(*) FROM bank_account")
                acc_count = (cur.fetchone() or (0,))[0]
                cur.execute(
                    'SELECT count(*) FROM bank_account b JOIN "user" u ON u.id = b.owner_id '
                    "WHERE u.email NOT LIKE 'demo______@example.com'"
                )
                onboarded = (cur.fetchone() or (0,))[0]
                cur.execute(
                    "SELECT count(*) FROM bank_account WHERE owner_id IS NULL AND hold_order IS NOT NULL"
                )
                spare_count = (cur.fetchone() or (0,))[0]
                bg_count = max(0, int(acc_count) - int(onboarded) - int(spare_count))
                log.info(
                    "bank already populated (%s txns); pass --replace to reload",
                    loaded_txns,
                )
                duration_ms = round((time.monotonic() - started) * 1000)
                _update_ingest(
                    conninfo,
                    run_id,
                    status="done",
                    stage="done",
                    ingested_rows=int(loaded_txns),
                    total_accounts=int(acc_count),
                    onboarded_bound=int(onboarded),
                    background_accounts=bg_count,
                    spare_slots=int(spare_count),
                    duration_ms=duration_ms,
                    finished_at=datetime.now(UTC),
                )
                return {
                    "ingested_rows": int(loaded_txns),
                    "total_accounts": int(acc_count),
                    "onboarded_bound": int(onboarded),
                    "background_accounts": bg_count,
                    "spare_slots": int(spare_count),
                }

        df = read(csv)
        raw_rows = len(df)
        log.info("read %s rows in %.0f s", raw_rows, time.monotonic() - started)
        accounts = sorted(set(df["from_account"]) | set(df["to_account"]))
        accounts_set = set(accounts)
        last = pd.Timestamp(REPLAY_DAYS[-1]) + pd.Timedelta(days=1)
        txns = df[df["at"] < last].drop(columns=["is_laundering"])
        ingested_rows = len(txns)
        tail_dropped = raw_rows - ingested_rows
        currencies = int(
            len(
                set(txns["payment_currency"].astype(str))
                | set(txns["receiving_currency"].astype(str))
            )
        )
        days_summary = _day_stats(txns)

        _update_ingest(
            conninfo,
            run_id,
            stage="binding_accounts",
            raw_rows=raw_rows,
            ingested_rows=ingested_rows,
            tail_dropped=tail_dropped,
            total_accounts=len(accounts),
            currencies=currencies,
            day_stats=days_summary,
        )

        with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
            if replace:
                _exec(
                    cur,
                    [
                        "TRUNCATE bank_transaction",
                        (
                            "DELETE FROM bank_account WHERE owner_id IS NULL OR owner_id IN "
                            "(SELECT id FROM \"user\" WHERE email LIKE 'demo______@example.com')"
                        ),
                        "DELETE FROM \"user\" WHERE email LIKE 'demo______@example.com'",
                    ],
                )
            else:
                _exec(cur, ["DELETE FROM bank_account WHERE owner_id IS NULL"])
            # Spares are numbered from 1 again below; an opened account holds no number.
            _exec(
                cur,
                [
                    "UPDATE bank_account SET hold_order = NULL WHERE owner_id IS NOT NULL"
                ],
            )

            cur.execute(
                "SELECT b.account_id FROM bank_account b "
                'JOIN "user" u ON u.id = b.owner_id '
                "WHERE u.email NOT LIKE 'demo______@example.com' "
                "ORDER BY b.opened_at ASC NULLS LAST, b.account_id ASC"
            )
            owned_ids = [r[0] for r in cur.fetchall()]
            already_ibm = {acc for acc in owned_ids if acc in accounts_set}
            provisional = [acc for acc in owned_ids if acc not in accounts_set]
            k_new = len(provisional)

            picked = pick_demo_accounts(df, k_new + SPARE, exclude=already_ibm)
            bound_new = picked[:k_new]
            spare = picked[k_new:]
            for old_id, new_id in zip(provisional, bound_new, strict=True):
                cur.execute(
                    "UPDATE bank_account SET account_id = %s, hold_order = NULL WHERE account_id = %s",
                    (new_id, old_id),
                )

            used_set = already_ibm | set(picked)
            background = [a for a in accounts if a not in used_set]
            onboarded_bound = len(already_ibm) + len(bound_new)
            log.info(
                "%s accounts (%s onboarded bound, %s background, %s spare), %s transactions",
                len(accounts),
                onboarded_bound,
                len(background),
                len(spare),
                ingested_rows,
            )

            _update_ingest(
                conninfo,
                run_id,
                stage="normalizing",
                onboarded_bound=onboarded_bound,
                background_accounts=len(background),
                spare_slots=len(spare),
            )

            if background:
                hashed = get_password_hash(PASSWORD)
                users = pd.DataFrame(
                    {
                        "id": [str(uuid.uuid4()) for _ in background],
                        "email": [EMAIL.format(i + 1) for i in range(len(background))],
                        "full_name": names(len(background)),
                    }
                )
                users["hashed_password"] = hashed
                users["is_active"] = True
                users["role"] = "applicant"
                users["is_superuser"] = False
                users["created_at"] = BACKGROUND_CREATED_AT
                _copy(cur, "user", list(users.columns), users)
                bg_owner_ids: list[str | None] = list(users["id"])
            else:
                bg_owner_ids = []

            bank = pd.DataFrame(
                {
                    "account_id": background + spare,
                    "owner_id": bg_owner_ids + [None] * len(spare),
                    "hold_order": [None] * len(background)
                    + list(range(1, len(spare) + 1)),
                }
            )
            bank["hold_order"] = bank["hold_order"].astype("Int64")
            _copy(cur, "bank_account", ["account_id", "owner_id", "hold_order"], bank)

            _update_ingest(conninfo, run_id, stage="loading_transactions")
            _exec(cur, [f"DROP INDEX IF EXISTS {name}" for name in TXN_INDEXES])
            txns = txns.assign(
                txn_id=txns.index, at=txns["at"].dt.strftime("%Y-%m-%d %H:%M")
            )
            cols = [
                "txn_id",
                "at",
                "from_account",
                "to_account",
                "amount_paid",
                "payment_currency",
                "amount_received",
                "receiving_currency",
                "payment_format",
            ]
            for start in range(0, len(txns), 1_000_000):
                _copy(
                    cur,
                    "bank_transaction",
                    cols,
                    txns[cols].iloc[start : start + 1_000_000],
                )
                log.info("transactions: %s", min(start + 1_000_000, len(txns)))

            _update_ingest(conninfo, run_id, stage="indexing")
            _exec(
                cur,
                [
                    f"CREATE INDEX {name} ON bank_transaction {on}"
                    for name, on in TXN_INDEXES.items()
                ]
                + [
                    "ANALYZE bank_transaction",
                    "ANALYZE bank_account",
                    'ANALYZE "user"',
                ],
            )
            conn.commit()

        duration_ms = round((time.monotonic() - started) * 1000)
        _update_ingest(
            conninfo,
            run_id,
            status="done",
            stage="done",
            duration_ms=duration_ms,
            finished_at=datetime.now(UTC),
        )
        log.info("done in %.0f s", time.monotonic() - started)
        return {
            "raw_rows": raw_rows,
            "ingested_rows": ingested_rows,
            "tail_dropped": tail_dropped,
            "total_accounts": len(accounts),
            "onboarded_bound": onboarded_bound,
            "background_accounts": len(background),
            "spare_slots": len(spare),
            "currencies": currencies,
            "duration_ms": duration_ms,
        }
    except Exception as exc:
        _update_ingest(
            conninfo,
            run_id,
            status="failed",
            stage="failed",
            error=str(exc)[:1000],
            finished_at=datetime.now(UTC),
        )
        raise


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, required=True, help="HI-Small_Trans.csv")
    parser.add_argument("--replace", action="store_true", help="empty the bank first")
    args = parser.parse_args()
    populate_bank(args.csv, replace=args.replace)


if __name__ == "__main__":
    main()
