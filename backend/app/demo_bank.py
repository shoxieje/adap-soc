"""Load the demo bank from IBM AML HI-Small: every account in the file becomes a bank account,
and the file's transactions up to the last replay day become its history.

    uv run python -m app.demo_bank --csv ../data/raw/ibm-aml/HI-Small_Trans.csv

- **Accounts.** All 515,088 accounts of the file (`<bank>/<account>`, the id the replay and
  the alerts use). A few are kept for people who pass onboarding live (`hold_order`); every
  other one gets a customer who can log in: `demo000001@example.com` onwards, in account-id
  order, password `pass12345`, a made-up Vietnamese name. The hash is made once and shared:
  hashing half a million times would take hours.
- **Transactions.** Every row up to the last replay day (10 Sep), `txn_id` = the row index as
  the replay counts it. The laundering label is read only to choose the kept accounts and is
  never stored.
- **Kept accounts.** Half sent laundering money on the first replay day, half never touch a
  laundering row, alternating, so the first live approvals meet both. Each has a short
  history a screen can show whole.

Bulk loads go through COPY with the indexes dropped and built again after. `--replace`
empties the bank first (its tables and the demo customers); without it, a loaded bank is left
as it is.
"""

import argparse
import io
import logging
import random
import time
import uuid
from collections.abc import Iterable
from pathlib import Path

import pandas as pd
import psycopg
from psycopg import sql

from app.core.config import settings
from app.core.security import get_password_hash
from ekyc.risk.replay.clock import REPLAY_DAYS

log = logging.getLogger("demo_bank")

PASSWORD = "pass12345"
EMAIL = "demo{:06d}@example.com"
KEPT = 20
KEPT_MAX_TXNS = 40
SEED = 163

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


def kept_accounts(df: pd.DataFrame, k: int = KEPT) -> list[str]:
    """`k` accounts, alternating: one that sent laundering money on the first replay day,
    one that never touches a laundering row; each with a short history."""
    sides = pd.concat(
        [
            df[["from_account", "is_laundering"]].set_axis(["acc", "l"], axis=1),
            df[["to_account", "is_laundering"]].set_axis(["acc", "l"], axis=1),
        ]
    )
    per = sides.groupby("acc")["l"].agg(["size", "sum"])
    short = per[per["size"] <= KEPT_MAX_TXNS]
    first = df[(df["at"].dt.date == REPLAY_DAYS[0]) & (df["is_laundering"] == 1)][
        "from_account"
    ].unique()
    dirty = sorted(set(first) & set(short.index))
    clean = sorted(short[(short["sum"] == 0) & (short["size"] >= 10)].index)
    rng = random.Random(SEED)
    dirty = rng.sample(dirty, min(k // 2, len(dirty)))
    clean = rng.sample(clean, k - len(dirty))
    out = []
    for i in range(k):
        pick = dirty if i % 2 == 0 and dirty else clean
        out.append(pick.pop(0))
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


def load(csv: Path, *, replace: bool) -> None:
    started = time.monotonic()
    conninfo = str(settings.DATABASE_URL).replace(
        "postgresql+psycopg://", "postgresql://"
    )
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM bank_account")
        row = cur.fetchone()
        loaded = row[0] if row else 0
        if loaded and not replace:
            log.info(
                "bank already loaded (%s accounts); --replace to load again", loaded
            )
            return

        df = read(csv)
        log.info("read %s rows in %.0f s", len(df), time.monotonic() - started)
        accounts = sorted(set(df["from_account"]) | set(df["to_account"]))
        kept = kept_accounts(df)
        kept_set = set(kept)
        customers = [a for a in accounts if a not in kept_set]
        last = pd.Timestamp(REPLAY_DAYS[-1]) + pd.Timedelta(days=1)
        txns = df[df["at"] < last].drop(columns=["is_laundering"])
        log.info(
            "%s accounts (%s kept for onboarding), %s transactions",
            len(accounts),
            len(kept),
            len(txns),
        )

        if replace:
            _exec(
                cur,
                [
                    "TRUNCATE bank_transaction",
                    "DELETE FROM bank_account",
                    "DELETE FROM \"user\" WHERE email LIKE 'demo______@example.com'",
                ],
            )

        hashed = get_password_hash(PASSWORD)
        users = pd.DataFrame(
            {
                "id": [str(uuid.uuid4()) for _ in customers],
                "email": [EMAIL.format(i + 1) for i in range(len(customers))],
                "full_name": names(len(customers)),
            }
        )
        users["hashed_password"] = hashed
        users["is_active"] = True
        users["role"] = "applicant"
        users["is_superuser"] = False
        users["created_at"] = pd.Timestamp.now(tz="UTC").isoformat()
        _copy(
            cur,
            "user",
            list(users.columns),
            users,
        )
        log.info("%s customers", len(users))

        bank = pd.DataFrame(
            {
                "account_id": customers + kept,
                "owner_id": list(users["id"]) + [None] * len(kept),
                "hold_order": [None] * len(customers) + list(range(1, len(kept) + 1)),
            }
        )
        bank["hold_order"] = bank["hold_order"].astype("Int64")
        _copy(cur, "bank_account", ["account_id", "owner_id", "hold_order"], bank)
        log.info("%s accounts", len(bank))

        _exec(cur, [f"DROP INDEX IF EXISTS {name}" for name in TXN_INDEXES])
        txns = txns.assign(
            txn_id=txns.index, at=txns["at"].dt.strftime("%Y-%m-%d %H:%M")
        )
        cols = ["txn_id", "at", "from_account", "to_account", "amount_paid",
                "payment_currency", "amount_received", "receiving_currency",
                "payment_format"]  # fmt: skip
        for start in range(0, len(txns), 1_000_000):
            _copy(
                cur,
                "bank_transaction",
                cols,
                txns[cols].iloc[start : start + 1_000_000],
            )
            log.info("transactions: %s", min(start + 1_000_000, len(txns)))
        _exec(
            cur,
            [
                f"CREATE INDEX {name} ON bank_transaction {on}"
                for name, on in TXN_INDEXES.items()
            ]
            + ["ANALYZE bank_transaction", "ANALYZE bank_account", 'ANALYZE "user"'],
        )
        conn.commit()
    log.info("done in %.0f s", time.monotonic() - started)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, required=True, help="HI-Small_Trans.csv")
    parser.add_argument("--replace", action="store_true", help="empty the bank first")
    args = parser.parse_args()
    load(args.csv, replace=args.replace)


if __name__ == "__main__":
    main()
