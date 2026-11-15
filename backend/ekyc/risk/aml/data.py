"""IBM AML HI-Small: the file as a frame, and the frozen time split (data.md §5-§7).

The split is three time ranges, not row lists: `[start, train_end)`, `[train_end, val_end)`,
`[val_end, end)`. Rows at or after `end` are the dropped tail (data.md §7). Train, L1 and
replay all cut the frame through `rows_in`, so no one re-splits.

`txn_id` is the 0-based row index in `HI-Small_Trans.csv`, as a string. `from_account` and
`to_account` are `<bank>/<account>`, the `AccountId` of `contracts/transaction.py`; the bank
is kept as the file writes it, never parsed as a number. Amounts stay strings here: the finance
tools turn them into `Decimal`, the feature code into floats.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import pandas as pd

TIMESTAMP_FORMAT = "%Y/%m/%d %H:%M"
COLUMNS = {
    "Timestamp": "at",
    "From Bank": "from_bank",
    "Account": "from_account",
    "To Bank": "to_bank",
    "Account.1": "to_account",
    "Amount Received": "amount_received",
    "Receiving Currency": "receiving_currency",
    "Amount Paid": "amount_paid",
    "Payment Currency": "payment_currency",
    "Payment Format": "payment_format",
    "Is Laundering": "is_laundering",
}
Part = Literal["train", "val", "test"]
PARTS: tuple[Part, ...] = ("train", "val", "test")
# `data/manifests/` sits beside `backend/` in the repo and in the image (backend/Dockerfile).
MANIFEST = (
    Path(__file__).resolve().parents[4]
    / "data"
    / "manifests"
    / "ibmaml-hismall-split-v1.json"
)


def load_manifest() -> dict[str, Any]:
    """The frozen `ibmaml-hismall-split v1`."""
    manifest: dict[str, Any] = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return manifest


def load_hismall(path: Path) -> pd.DataFrame:
    """Read `HI-Small_Trans.csv`: our column names, parsed timestamps, account ids, `txn_id`."""
    # Banks are ids, not numbers: read as text, so `010` stays `010`.
    exact = [
        "From Bank",
        "Account",
        "To Bank",
        "Account.1",
        "Amount Received",
        "Amount Paid",
    ]
    few = ["Receiving Currency", "Payment Currency", "Payment Format"]
    dtype = dict.fromkeys(exact, "str") | dict.fromkeys(few, "category")
    df = pd.read_csv(path, dtype=dtype).rename(columns=COLUMNS)
    df["at"] = pd.to_datetime(df["at"], format=TIMESTAMP_FORMAT)
    for side in ("from", "to"):
        df[f"{side}_account"] = df[f"{side}_bank"] + "/" + df[f"{side}_account"]
    df["txn_id"] = df.index.astype(str)
    return df


def _between(
    at: pd.Series[pd.Timestamp], lo: pd.Timestamp, hi: pd.Timestamp | None = None
) -> pd.Series[bool]:
    return at >= lo if hi is None else (at >= lo) & (at < hi)


def _count(df: pd.DataFrame, mask: pd.Series[bool]) -> dict[str, int]:
    return {
        "rows": int(mask.sum()),
        "laundering": int(df.loc[mask, "is_laundering"].sum()),
    }


def make_split(
    df: pd.DataFrame, *, train_end: datetime, val_end: datetime, end: datetime
) -> dict[str, Any]:
    """The split manifest: one time range per part, the dropped tail, counts per day."""
    if any(b.tzinfo is not None for b in (train_end, val_end, end)):
        raise ValueError("boundaries are naive, like the file's timestamps")
    at = df["at"]
    cuts = [at.min(), *(pd.Timestamp(b) for b in (train_end, val_end, end))]
    if not cuts[0] < cuts[1] < cuts[2] < cuts[3]:  # False on an empty frame (NaT) too
        raise ValueError(
            "boundaries must be in time order and after the first transaction"
        )
    parts = {
        part: {"start": lo.isoformat(), "end": hi.isoformat()}
        | _count(df, _between(at, lo, hi))
        for part, lo, hi in zip(PARTS, cuts[:-1], cuts[1:], strict=True)
    }
    empty = [part for part, c in parts.items() if c["rows"] == 0]
    if empty:
        raise ValueError(f"no rows in {', '.join(empty)}")
    days = df.groupby(at.dt.floor("D"), sort=True)["is_laundering"].agg(["size", "sum"])
    per_day = [
        {
            "day": day.date().isoformat(),
            "rows": int(rows),
            "laundering": int(laundering),
        }
        for day, rows, laundering in days.itertuples()
    ]
    return {
        "parts": parts,
        "dropped_tail": {"from": cuts[3].isoformat()}
        | _count(df, _between(at, cuts[3])),
        "per_day": per_day,
    }


def rows_in(df: pd.DataFrame, manifest: dict[str, Any], part: Part) -> pd.DataFrame:
    """The rows of one part, in file order, `txn_id` untouched.

    Raises `ValueError` when the frame is not the file the manifest was frozen from: the part
    must hold the manifest's row and laundering counts.
    """
    frozen = manifest["parts"][part]
    mask = _between(
        df["at"], pd.Timestamp(frozen["start"]), pd.Timestamp(frozen["end"])
    )
    found = _count(df, mask)
    if found != {k: frozen[k] for k in found}:
        raise ValueError(
            f"{part}: the frame has {found}, the manifest froze "
            f"{frozen['rows']} rows, {frozen['laundering']} laundering: not the same file"
        )
    return df[mask]
