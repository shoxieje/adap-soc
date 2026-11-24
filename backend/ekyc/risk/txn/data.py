"""PaySim for #11: read it light, and freeze a time split by `step` (data.md §6).

The file has 6.36 M rows, so only the columns #11 may use are read, in chunks, in small dtypes:

- **never read:** `oldbalanceOrg`, `newbalanceOrig`, `oldbalanceDest`, `newbalanceDest` (a fraud
  transfer is cancelled, so the balances after it give the label away: data.md §3) and
  `isFlaggedFraud` (the simulator's own rule on the label's side: the same risk);
- **account names** become 64-bit hashes (`pd.util.hash_array`), chunk by chunk, with no
  dictionary of 6 M strings; two names collide with probability about 2e-6 over the file;
- `dest_is_merchant` is the first letter of `nameDest` (`M...` is a merchant), kept because the
  rule "many senders to one account" is normal for a merchant.

`step` is one hour of the simulation. A part is a range of steps `[start, end)`; the manifest
`data/manifests/paysim-split-v1.json` holds ranges and counts, never rows, and is written once.
"""

import json
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

TYPES = ("CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER")
USECOLS = ["step", "type", "amount", "nameOrig", "nameDest", "isFraud"]
Part = Literal["train", "val", "test"]
PARTS: tuple[Part, ...] = ("train", "val", "test")
MANIFEST = (
    Path(__file__).resolve().parents[4] / "data" / "manifests" / "paysim-split-v1.json"
)
SOURCE = MANIFEST.parents[1] / "raw" / "paysim" / "PS_20174392719_1491204439457_log.csv"
TRAIN_SHARE, VAL_SHARE = 0.70, 0.15  # of the steps (data.md §3: train <= 70%)


def _account(names: pd.Series) -> np.ndarray:
    """A 64-bit hash of each name: equal names give equal numbers."""
    return pd.util.hash_array(names.to_numpy(dtype=object)).view(np.int64)


def load_paysim(path: Path, *, chunk_rows: int = 500_000) -> pd.DataFrame:
    """The usable columns, in file order: `step` (int16), `type` (index in `TYPES`, int8),
    `amount` (float64), `orig` and `dest` (hashed accounts, int64), `dest_is_merchant` (bool),
    `is_fraud` (int8). The index is the row number in the file."""
    types = {t: i for i, t in enumerate(TYPES)}
    parts = []
    for chunk in pd.read_csv(path, usecols=USECOLS, chunksize=chunk_rows):
        unknown = set(chunk["type"].unique()) - set(TYPES)
        if unknown:
            raise ValueError(f"unknown transaction type: {sorted(unknown)}")
        if not chunk["isFraud"].isin([0, 1]).all():
            raise ValueError("isFraud must be 0 or 1")
        parts.append(
            pd.DataFrame(
                {
                    "step": chunk["step"].astype("int16"),
                    "type": chunk["type"].map(types).astype("int8"),
                    "amount": chunk["amount"].astype("float64"),
                    "orig": _account(chunk["nameOrig"]),
                    "dest": _account(chunk["nameDest"]),
                    "dest_is_merchant": chunk["nameDest"]
                    .str.startswith("M")
                    .to_numpy(),
                    "is_fraud": chunk["isFraud"].astype("int8"),
                },
                index=chunk.index,
            )
        )
    df = pd.concat(parts) if parts else pd.DataFrame()
    if df.empty:
        raise ValueError(f"{path} has no rows")
    return df


def default_boundaries(max_step: int) -> tuple[int, int]:
    """`(train_end, val_end)`, exclusive: the first 70% of the steps train, the next 15% val."""
    return (
        int(TRAIN_SHARE * max_step) + 1,
        int((TRAIN_SHARE + VAL_SHARE) * max_step) + 1,
    )


def _count(df: pd.DataFrame, mask: pd.Series[bool]) -> dict[str, int]:
    return {"rows": int(mask.sum()), "fraud": int(df.loc[mask, "is_fraud"].sum())}


def make_split(df: pd.DataFrame, *, train_end: int, val_end: int) -> dict[str, Any]:
    """The split manifest: one step range per part, with its counts."""
    if df.empty:
        raise ValueError("cannot split an empty frame")
    first, last = int(df["step"].min()), int(df["step"].max())
    cuts = [first, train_end, val_end, last + 1]
    if not cuts[0] < cuts[1] < cuts[2] < cuts[3]:
        raise ValueError("boundaries must be in step order, inside the file's steps")
    parts = {
        part: {"start_step": lo, "end_step": hi}
        | _count(df, (df["step"] >= lo) & (df["step"] < hi))
        for part, lo, hi in zip(PARTS, cuts[:-1], cuts[1:], strict=True)
    }
    return {"parts": parts}


def load_manifest() -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return manifest


def rows_in(df: pd.DataFrame, manifest: dict[str, Any], part: Part) -> pd.DataFrame:
    """The rows of one part, in file order. Raises `ValueError` when the frame is not the file
    the manifest was frozen from: the part must hold the manifest's row and fraud counts."""
    frozen = manifest["parts"][part]
    mask = (df["step"] >= frozen["start_step"]) & (df["step"] < frozen["end_step"])
    found = _count(df, mask)
    if found != {k: frozen[k] for k in found}:
        raise ValueError(
            f"{part}: the frame has {found}, the manifest froze {frozen['rows']} rows, "
            f"{frozen['fraud']} fraud: not the same file"
        )
    return pd.DataFrame(df[mask])
