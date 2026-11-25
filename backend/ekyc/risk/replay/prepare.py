"""The frame the replay runs on: the file's part, prepared and cached, moved in time if asked.

`shift_to` moves every transaction by a whole number of days, so that the last day of the part
lands on a fixed anchor date (`--as-of 2026-11-25`): the demo then shows alerts of "today"
though the file is September 2022.

Why a whole number of days, and why a date you pass in. The features read time only through
`dt.floor("D")` (the window, D-040) and `dt.floor("h")` (the velocity rules' clock hour), and
order; none reads a weekday, an hour of the day or a calendar date. A shift by whole days keeps
every transaction's hour and every window, so scores, flags and explanations are the same.
An `alert_id` and the store's key `(account_id, window_start)` carry the date, so the anchor
must be a value the caller gives: an anchor of "today" would open a second set of alerts for
the same transactions when the replay is run again on another day. The anchor is applied to the
whole part before `--max-windows` cuts it, so the same transaction gets the same date however
many windows are run.
"""

import hashlib
import os
import zipfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from ekyc.risk.aml import data
from ekyc.risk.aml.data import (
    MANIFEST,
    PARTS,
    Part,
    load_hismall,
    load_manifest,
    rows_in,
)
from ekyc.risk.replay.clock import day_kind

LABEL = "is_laundering"
ACCOUNTS = ("from_account", "to_account")
# `data/generated/` is git-ignored: the cache holds a slice of the dataset, never in git
CACHE_DIR = MANIFEST.parents[1] / "generated" / "replay-cache"


def shift_to(df: pd.DataFrame, anchor: date) -> pd.DataFrame:
    """`df` with every `at` moved by the whole days that put the last day of `df` on `anchor`.

    The file is not touched: this is a copy of the column in memory, made before any feature
    is computed. An empty frame is returned as it is.
    """
    if df.empty:
        return df
    last = df["at"].max().normalize()
    return df.assign(at=df["at"] + (pd.Timestamp(anchor) - last))


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """What the replay needs from `load_hismall`'s frame, and nothing else.

    The label is dropped (the replay never reads it). The two account columns become one shared
    categorical with its categories in sorted order: comparing a categorical with an account id
    compares integer codes, not strings (the alert loop in `service.replay_aml_windows` does it
    once per alert: about 60 s of a 90 s replay of 1,342 alerts as strings, a few seconds as
    codes), and sorted categories keep `groupby(sort=True)` in the same order as strings. The
    alerts are the same: checked on the whole test part, alert by alert.
    """
    out = df.drop(columns=LABEL, errors="ignore")
    seen = pd.unique(pd.concat([out[c] for c in ACCOUNTS]))
    cats = pd.Index(sorted(seen))
    return out.assign(**{c: pd.Categorical(out[c], categories=cats) for c in ACCOUNTS})


@dataclass(frozen=True)
class Loaded:
    df: pd.DataFrame
    cache: Literal["hit", "miss", "off"]


def _key(source: Path, part: Part | Literal["all"]) -> str:
    """Changes with the file (size, mtime), the part, the frozen split and the code that
    reads and prepares it, so a stale cache is never found."""
    st = source.stat()
    h = hashlib.sha256()
    for piece in (part, str(st.st_size), str(st.st_mtime_ns)):
        h.update(piece.encode() + b"\0")
    for path in (MANIFEST, Path(data.__file__), Path(__file__)):
        h.update(path.read_bytes())
    return h.hexdigest()[:16]


def _save(df: pd.DataFrame, path: Path) -> None:
    """Plain NumPy arrays (read back with `allow_pickle=False`): no pyarrow here, no pickle."""
    arrays: dict[str, Any] = {
        "columns": np.array(list(df.columns)),
        "index": df.index.to_numpy("int64"),
    }
    for c in df.columns:
        s = df[c]
        if isinstance(s.dtype, pd.CategoricalDtype):
            arrays[f"{c}:codes"] = s.cat.codes.to_numpy()
            arrays[f"{c}:categories"] = np.array(s.cat.categories.tolist(), dtype="U")
        elif s.dtype.kind == "M":
            arrays[f"{c}:time"] = s.to_numpy("datetime64[ns]").astype("int64")
            arrays[f"{c}:unit"] = np.array(str(s.dtype))
        elif pd.api.types.is_string_dtype(s.dtype):
            arrays[f"{c}:text"] = s.to_numpy(object).astype("U")
        else:
            raise TypeError(f"cannot cache column {c!r} of type {s.dtype}")
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as f:
        np.savez_compressed(f, **arrays)
    os.replace(tmp, path)


def _load(path: Path) -> pd.DataFrame:
    with np.load(path, allow_pickle=False) as z:
        index = pd.Index(z["index"])
        cols: dict[str, pd.Series | pd.Categorical] = {}
        for c in z["columns"].tolist():
            if f"{c}:codes" in z:
                cats = pd.Index(z[f"{c}:categories"].tolist())
                kind = pd.CategoricalDtype(cats)
                cols[c] = pd.Categorical.from_codes(z[f"{c}:codes"], dtype=kind)
            elif f"{c}:time" in z:
                t = pd.to_datetime(z[f"{c}:time"], unit="ns")
                cols[c] = pd.Series(t.astype(str(z[f"{c}:unit"])), index=index)
            else:
                cols[c] = pd.Series(z[f"{c}:text"].tolist(), index=index, dtype="str")
    return pd.DataFrame(cols, index=index)


def load_part(
    source: Path, part: Part | Literal["all"], *, cache_dir: Path | None
) -> Loaded:
    """The prepared rows of `part` (`train`, `val`, `test`, or `all`) of `source`.

    With `cache_dir`, the prepared frame is kept there as `<part>-<key>.npz` and read back on
    the next run; the key changes with the CSV, the split and this code, and an older file of
    the part is deleted when a new one is written. A file that cannot be read is a miss, never
    an error. Only the prepared rows are cached, not features and not scores: scores follow the
    model and the threshold, and the features cost about 9 s of a replay.
    """
    path = None if cache_dir is None else cache_dir / f"{part}-{_key(source, part)}.npz"
    if path is not None and path.is_file():
        try:
            return Loaded(_load(path), "hit")
        except OSError, ValueError, KeyError, zipfile.BadZipFile:
            pass
    df = load_hismall(source)
    if part != "all":
        df = rows_in(df, load_manifest(), part)
    df = prepare(df)
    if path is None:
        return Loaded(df, "off")
    path.parent.mkdir(parents=True, exist_ok=True)
    for old in path.parent.glob(f"{part}-*.npz"):
        old.unlink()
    _save(df, path)
    return Loaded(df, "miss")


def clear_cache(cache_dir: Path) -> int:
    """Delete the cache files; returns how many."""
    files = list(cache_dir.glob("*.npz"))
    for f in files:
        f.unlink()
    return len(files)


class DayFrames:
    """One replay day's prepared rows. The part holding the day is loaded once (from the
    cache when it is there) and kept, so each later day is a filter, not a file read.

    `split=False` reads the whole file as one part (`all`): for a file that is not the full
    HI-Small, as the CLI's `--part all`."""

    def __init__(
        self, source: Path, *, cache_dir: Path | None = CACHE_DIR, split: bool = True
    ) -> None:
        self.source, self.cache_dir, self.split = source, cache_dir, split
        self._parts: dict[str, pd.DataFrame] = {}

    def __call__(self, day: date) -> pd.DataFrame:
        part: Part | Literal["all"] = (
            ("val" if day_kind(day) == "validation" else "test")
            if self.split
            else "all"
        )
        if part not in self._parts:
            self._parts[part] = load_part(
                self.source, part, cache_dir=self.cache_dir
            ).df
        df = self._parts[part]
        rows: pd.DataFrame = df[df["at"].dt.floor("D") == pd.Timestamp(day)]
        return rows

    def history(self, day: date, days: int) -> pd.DataFrame | None:
        """The rows of the `days` days before `day`, from whichever parts hold them (train
        for the first replay day): what a multi-day model reads besides the day itself.
        None when there is nothing before."""
        lo, hi = pd.Timestamp(day - timedelta(days=days)), pd.Timestamp(day)
        if not self.split:
            names: list[Part | Literal["all"]] = ["all"]
        else:
            parts = load_manifest()["parts"]
            names = [
                p
                for p in PARTS
                if pd.Timestamp(parts[p]["start"]) < hi
                and pd.Timestamp(parts[p]["end"]) > lo
            ]
        frames = []
        for part in names:
            if part not in self._parts:
                self._parts[part] = load_part(
                    self.source, part, cache_dir=self.cache_dir
                ).df
            df = self._parts[part]
            frames.append(df[(df["at"] >= lo) & (df["at"] < hi)])
        rows = pd.concat(frames) if frames else None
        return rows if rows is not None and len(rows) else None
