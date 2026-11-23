"""Compare structured claims to the check they refer to, with no prose inference."""

from collections.abc import Mapping, Sequence

from ekyc.contracts.check import CheckStatus


def claims_match(
    claims: Sequence[tuple[str, CheckStatus]],
    statuses: Mapping[str, CheckStatus],
) -> bool:
    cited = {check for check, _ in claims}
    return (
        len(cited) == len(claims)
        and {c for c, status in statuses.items() if status != "pass"} <= cited
        and all(statuses.get(check) == status for check, status in claims)
    )
