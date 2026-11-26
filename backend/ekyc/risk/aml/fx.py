"""fx_v1 (data.md §5): one fixed rate per currency, in units per US Dollar.

A rate is a ratio of sums over the rows that pay or receive US Dollars on one side: the
other currency's total over the dollars' total, both directions together. Summing lets the
large amounts set the rate, so rounding to the cent on small ones does not move it. A rate
keeps `SIGNIFICANT_DIGITS`.

The rates are fixed only if every cross-currency row agrees with them, through the dollar
for a pair without one: what it received is what it paid times the rate, within half a unit
of the last digit each amount is written with (the file rounds both) plus `RATE_TOLERANCE`
of the expected amount (a derived rate is not exact, and amounts reach 1e11). `derive_fx`
refuses otherwise, so a table it returns is one the rows support.
"""

import argparse
import json
import sys
from collections import defaultdict
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal, localcontext
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ekyc.io import file_sha256, write_once
from ekyc.risk.aml.data import MANIFEST, load_hismall, load_manifest, rows_in
from ekyc.risk.aml.split import SOURCE

BASE = "US Dollar"
FX = MANIFEST.parent / "fx-v1.json"
# How far a row may sit from the table, as a share of what it should receive, on top of the
# rounding of its two amounts. A derived rate is exact only to about 1e-9 (1e-5 for Bitcoin,
# written to 6 decimals), which on a 1e9 transfer is far more than a cent. W2 on train: the
# rows furthest off were 2.1e-5 (Bitcoin) and 4e-9 (the rest); 1e-4 leaves 5x headroom.
RATE_TOLERANCE = Decimal("1e-4")
# Digits a rate keeps: 1e-10 relative, far inside RATE_TOLERANCE, and short enough to review.
SIGNIFICANT_DIGITS = 10


def _half_unit(amount: Decimal) -> Decimal:
    """Half a unit of the last digit `amount` is written with: `0.005` for `"12.34"`."""
    return Decimal(1).scaleb(int(amount.as_tuple().exponent)) / 2


def derive_fx(df: pd.DataFrame) -> dict[str, Decimal]:
    """Units of each currency per US Dollar, from the frame's rows with a dollar side.

    Raises `ValueError` when a same-currency row pays and receives different amounts, when a
    currency has no dollar pair, or when a cross-currency row is off the rates beyond rounding.
    """
    same = df["payment_currency"].astype(str) == df["receiving_currency"].astype(str)
    differ = same & (df["amount_paid"] != df["amount_received"])  # text first: 3 M rows
    unequal = sum(
        Decimal(p) != Decimal(r)
        for p, r in zip(
            df.loc[differ, "amount_paid"],
            df.loc[differ, "amount_received"],
            strict=True,
        )
    )
    if unequal:
        raise ValueError(
            f"same-currency rows that pay and receive different amounts: {unequal}"
        )
    cross = [
        (Decimal(paid), paid_in, Decimal(received), received_in)
        for paid, paid_in, received, received_in in zip(
            df["amount_paid"],
            df["payment_currency"].astype(str),
            df["amount_received"],
            df["receiving_currency"].astype(str),
            strict=True,
        )
        if paid_in != received_in
    ]
    units: defaultdict[str, Decimal] = defaultdict(Decimal)
    dollars: defaultdict[str, Decimal] = defaultdict(Decimal)
    for paid, paid_in, received, received_in in cross:
        if paid_in == BASE:
            units[received_in] += received
            dollars[received_in] += paid
        elif received_in == BASE:
            units[paid_in] += paid
            dollars[paid_in] += received
    seen = set(df["payment_currency"].astype(str)) | set(
        df["receiving_currency"].astype(str)
    )
    missing = sorted(seen - set(units) - {BASE})
    if missing:
        raise ValueError(f"no US Dollar pair: {', '.join(missing)}")
    with (
        localcontext() as ctx
    ):  # the rows below are checked against these rounded rates
        ctx.prec = SIGNIFICANT_DIGITS
        fx = {BASE: Decimal(1)} | {c: units[c] / dollars[c] for c in units}

    off, worst = 0, Decimal(0)
    for paid, paid_in, received, received_in in cross:
        rate = fx[received_in] / fx[paid_in]
        expected = paid * rate
        error = abs(received - expected)
        slack = (
            _half_unit(received) + rate * _half_unit(paid) + RATE_TOLERANCE * expected
        )
        off += error > slack
        if expected:
            worst = max(worst, error / expected)
    if off:
        raise ValueError(
            f"{off} of {len(cross)} cross-currency rows are off the rates beyond "
            f"rounding and {RATE_TOLERANCE}; largest relative error {worst:.1e}"
        )
    return fx


def usd_equiv(
    amounts: pd.Series[str], currencies: pd.Series[Any], fx: dict[str, Decimal]
) -> pd.Series[float]:
    """Amounts as US Dollar floats: model inputs only, never quoted as money (data.md §5).

    `currencies` is text or categories, as `load_hismall` gives them. A currency missing
    from `fx` raises `ValueError`: #12 reports `error`, never a NaN feature. For categories
    the check reads the category list, once, so a category the table lacks raises even when
    no row uses it.
    """
    if isinstance(currencies.dtype, pd.CategoricalDtype):
        codes, names = currencies.cat.codes.to_numpy(), currencies.cat.categories
    else:
        codes, names = pd.factorize(currencies, use_na_sentinel=True)
    unknown = sorted(str(n) for n in names if n not in fx)
    if (codes < 0).any():
        unknown.append("nan")
    if unknown:
        raise ValueError(f"not in the FX table: {', '.join(unknown)}")
    rates = np.array([float(fx[n]) for n in names], dtype="float64")
    per_dollar = rates[codes] if len(rates) else np.empty(0, dtype="float64")
    usd: pd.Series[float] = amounts.astype(float) / per_dollar
    return usd


def usd_amounts(df: pd.DataFrame, fx: dict[str, Decimal]) -> pd.DataFrame:
    """What each row paid and received in US Dollars, `paid_usd` and `received_usd`, indexed
    like `df`. Computed once by the caller and handed to `window_features` and
    `velocity_rules`, which never convert again."""
    return pd.DataFrame(
        {
            "paid_usd": usd_equiv(df["amount_paid"], df["payment_currency"], fx),
            "received_usd": usd_equiv(
                df["amount_received"], df["receiving_currency"], fx
            ),
        }
    )


def write_fx(
    path: Path, fx: dict[str, Decimal], *, derived_from: dict[str, str]
) -> None:
    """Write the table as fixed-format JSON (sorted keys, LF), so the same rows give the same
    bytes and the same `fx_sha256` on every machine."""
    table = {
        "name": "fx",
        "version": "v1",
        "base": BASE,
        "units_per_usd": {c: str(r) for c, r in fx.items()},
        "derived_from": derived_from,
    }
    text = json.dumps(table, indent=2, sort_keys=True) + "\n"
    write_once(path, text)


def load_fx(path: Path = FX) -> dict[str, Decimal]:
    """Units per US Dollar, exactly as written."""
    table = json.loads(path.read_text(encoding="utf-8"))
    return {c: Decimal(r) for c, r in table["units_per_usd"].items()}


@lru_cache(maxsize=1)
def cached_fx() -> dict[str, Decimal]:
    """Process-cached `fx-v1.json` rates (units per US Dollar)."""
    return load_fx()


def to_usd(amount: Decimal, currency: str, fx: Mapping[str, Decimal]) -> Decimal:
    """Convert one display amount to US Dollars (2 decimal places) via `fx`."""
    key = BASE if currency == "USD" else currency
    rate = fx.get(key)
    if rate is None:
        raise ValueError(f"not in the FX table: {currency}")
    return (amount / rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fx_sha256(path: Path = FX) -> str:
    """SHA-256 of the table file's bytes: the `fx_v1` hash a run manifest records."""
    return file_sha256(path)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write", action="store_true", help="write the table")
    args = p.parse_args(argv)
    if args.write and FX.exists():
        sys.stderr.write(f"{FX} is frozen: a different table is a new version\n")
        return 2
    if not SOURCE.is_file():
        sys.stderr.write(f"missing {SOURCE}: run data/download/ibm_aml.py first\n")
        return 2

    manifest = load_manifest()
    train = rows_in(load_hismall(SOURCE), manifest, "train")
    table = derive_fx(train)
    for currency in sorted(table):
        sys.stdout.write(f"{currency:<20}{table[currency]}\n")
    if not args.write:
        return 0
    derived_from = {
        "split": "ibmaml-hismall-split v1",
        "part": "train",
        "source_sha256": manifest["source"]["sha256"],
    }
    write_fx(FX, table, derived_from=derived_from)
    sys.stdout.write(f"wrote {FX}, sha256 {fx_sha256(FX)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
