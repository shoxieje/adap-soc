"""Generate the fixed synthetic rule-check smoke manifest for C2."""

import argparse
import json
import random
from dataclasses import asdict
from datetime import date
from pathlib import Path

from gen_cccd import generate_fields

SEED = 20261123
AS_OF = date(2026, 11, 23)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rng = random.Random(SEED)

    def identity() -> dict[str, str]:
        return {**asdict(generate_fields(rng, AS_OF)), "full_name": "Mẫu Kiểm Thử"}

    def case(
        name: str, fields: dict[str, str], outcome: str, **checks: str
    ) -> dict[str, object]:
        return {
            "case_id": f"synthetic-{name}",
            "fixture_ocr": fields,
            "expected": outcome,
            "expected_checks": checks,
        }

    clean, invalid, blacklisted, burst = (identity() for _ in range(4))
    invalid["id_number"] = "000" + invalid["id_number"][3:]
    blacklisted.update(
        full_name="Mau Thu Nghim",
        dob="01/01/2000",
        sex="Nam",
        expiry_date="01/01/2040",
        id_number="001200" + blacklisted["id_number"][-6:],
    )
    applicants = [
        case(
            "clean",
            clean,
            "GREEN",
            cccd_rules="pass",
            blacklist="pass",
            attempt_pattern="pass",
        ),
        case("invalid-province", invalid, "RED", cccd_rules="hard_fail"),
        case("blacklisted", blacklisted, "RED", blacklist="hard_fail"),
        *[
            case(
                f"burst-{attempt}",
                burst,
                "AMBER" if attempt == 6 else "GREEN",
                attempt_pattern="fail" if attempt == 6 else "pass",
            )
            for attempt in range(1, 7)
        ],
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(
            {
                "version": "applicants-c2-smoke-v1",
                "as_of": AS_OF.isoformat(),
                "seed": SEED,
                "applicants": applicants,
            },
            file,
            ensure_ascii=False,
            indent=2,
        )


if __name__ == "__main__":
    main()
