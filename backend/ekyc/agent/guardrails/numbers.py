"""Exact number provenance for a quoted value and its named source field."""

import re
from decimal import Decimal

_PLAIN = re.compile(r"[+-]?[0-9]+(?:[.,][0-9]+)?")
_GROUPED = (
    (r"[+-]?[0-9]{1,3}(?: [0-9]{3})+(?:[.,][0-9]+)?", " ", ","),
    (r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+\.[0-9]+", ",", "."),
    (r"[+-]?[0-9]{1,3}(?:\.[0-9]{3})+,[0-9]+", ".", ","),
)


def number_matches(quote: str, expected: float | Decimal, *, ratio: bool) -> bool:
    value = " ".join(quote.split())
    percentage = value.endswith("%")
    if percentage:
        if not ratio or not 0 <= expected <= 1:
            return False
        value = value[:-1].strip()

    if _PLAIN.fullmatch(value):
        normalized = value.replace(",", ".")
    else:
        for pattern, grouping, decimal in _GROUPED:
            if re.fullmatch(pattern, value):
                normalized = value.replace(grouping, "").replace(decimal, ".")
                break
        else:
            return False

    number = Decimal(normalized)
    if percentage:
        sign, digits, exponent = number.as_tuple()
        assert isinstance(exponent, int)
        number = Decimal((sign, digits, exponent - 2))
    return number == Decimal(str(expected))
