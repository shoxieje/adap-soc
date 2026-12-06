"""L1 #8 blacklist: seeded variants against a simulated list, and false hits on clean people.

    uv run --directory backend python ../eval/l1/blacklist.py --part val --out <file.json>

A simulated list of 200 generated people (gen_cccd names and birth dates; no real person) is
injected into the check, as its module allows. Each listed person is queried as typed on a
card in one of six ways: exact, without diacritics, lower case, one typo (a substitution,
deletion, insertion or swap), words reordered, and with another ID number. Hard negatives are
a listed name with another birth date and a listed name with two typos (both must not match).
1,000 other generated people are the clean applicants. B2 is exact matching of the casefolded
name and the birth date. The part seeds the generator, so `val` and `test` never share people.
"""

import argparse
import dataclasses
import json
import random
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from ekyc.checks.blacklist import Blacklist, BlacklistEntry, _name_key
from ekyc.checks.document.rules import parse_date
from ekyc.contracts.check import CheckInput
from ekyc.policy.thresholds import load_thresholds

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "data"))
from gen_cccd import (  # type: ignore[import-not-found]  # noqa: E402
    CardFields,
    generate_fields,
)

AS_OF = date(2026, 12, 5)
LISTED = 200
CLEAN = 1000
VARIANTS = ["exact", "unaccented", "lower_case", "one_typo", "reordered", "other_id"]
STRIP = str.maketrans(
    "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ",
    "AAAAAAAAAAAAAAAAADEEEEEEEEEEEIIIIIOOOOOOOOOOOOOOOOOUUUUUUUUUUUYYYYY",
)


def typo(name: str, rng: random.Random) -> str:
    i = rng.randrange(1, len(name) - 1)
    while name[i] == " " or name[i - 1] == " ":
        i = rng.randrange(1, len(name) - 1)
    kind = rng.choice(["sub", "del", "ins", "swap"])
    if kind == "sub":
        return name[:i] + ("A" if name[i] != "A" else "E") + name[i + 1 :]
    if kind == "del":
        return name[:i] + name[i + 1 :]
    if kind == "ins":
        return name[:i] + "H" + name[i:]
    return name[: i - 1] + name[i] + name[i - 1] + name[i + 1 :]


def distance(a: str, b: str) -> int:
    """Optimal string alignment distance (a swap is one edit), as the check counts typos."""
    d = [
        [max(i, j) if min(i, j) == 0 else 0 for j in range(len(b) + 1)]
        for i in range(len(a) + 1)
    ]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(
                d[i - 1][j] + 1,
                d[i][j - 1] + 1,
                d[i - 1][j - 1] + (a[i - 1] != b[j - 1]),
            )
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def variant(f: CardFields, kind: str, rng: random.Random) -> dict[str, str]:
    q = {"full_name": f.full_name, "dob": f.dob, "id_number": f.id_number}
    if kind == "unaccented":
        q["full_name"] = f.full_name.translate(STRIP)
    elif kind == "lower_case":
        q["full_name"] = f.full_name.lower()
    elif kind == "one_typo":
        q["full_name"] = typo(f.full_name, rng)
    elif kind == "reordered":
        words = f.full_name.split()
        q["full_name"] = " ".join(words[1:] + words[:1])
    elif kind == "other_id":
        q["id_number"] = f.id_number[:6] + f"{rng.randrange(10**6):06d}"
    return q


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=["val", "test"], default="val")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rng = random.Random(f"blacklist-l1-{args.part}")
    people = [generate_fields(rng, AS_OF) for _ in range(LISTED + CLEAN)]
    listed, clean = people[:LISTED], people[LISTED:]
    entries = tuple(
        BlacklistEntry(f"sim-{i:03d}", f.full_name, parse_date(f.dob) or AS_OF)
        for i, f in enumerate(listed)
    )
    check = Blacklist(entries)
    exact = {(f.full_name.casefold(), f.dob) for f in listed}
    cfg = load_thresholds().checks["blacklist"]

    def ours(q: dict[str, str]) -> bool:
        inp = CheckInput(subject_id="l1", as_of=AS_OF, refs={}, fields=q)
        return check.run(inp, cfg).status == "hard_fail"

    def b2(q: dict[str, str]) -> bool:
        return (q["full_name"].casefold(), q["dob"]) in exact

    queries: list[tuple[str, bool, dict[str, str]]] = []
    for i, f in enumerate(listed):
        queries.append(
            (
                VARIANTS[i % len(VARIANTS)],
                True,
                variant(f, VARIANTS[i % len(VARIANTS)], rng),
            )
        )
        dob = (parse_date(f.dob) or AS_OF) + timedelta(days=rng.randint(1, 900))
        queries.append(
            (
                "hard_other_dob",
                False,
                {**variant(f, "exact", rng), "dob": dob.strftime("%d/%m/%Y")},
            )
        )
        two = typo(typo(f.full_name, rng), rng)
        while distance(_name_key(two), _name_key(f.full_name)) < 2:
            two = typo(typo(f.full_name, rng), rng)
        queries.append(
            ("hard_two_typos", False, {**variant(f, "exact", rng), "full_name": two})
        )
    listed_keys = {(f.full_name, f.dob) for f in listed}
    for f in clean:
        if (f.full_name, f.dob) not in listed_keys:
            queries.append(("clean", False, dataclasses.asdict(f)))
    tally: dict[str, dict[Literal["ours", "b2"], Counter[str]]] = {}
    for kind, positive, q in queries:
        for name, fn in (("ours", ours), ("b2", b2)):
            hit = fn(q)
            c = tally.setdefault(kind, {"ours": Counter(), "b2": Counter()})[name]  # type: ignore[index]
            c["n"] += 1
            c["hit"] += hit
            c[
                "tp"
                if positive and hit
                else "fp"
                if hit
                else "fn"
                if positive
                else "tn"
            ] += 1

    def summary(name: Literal["ours", "b2"]) -> dict[str, object]:
        tp = sum(t[name]["tp"] for t in tally.values())
        fp = sum(t[name]["fp"] for t in tally.values())
        fn = sum(t[name]["fn"] for t in tally.values())
        clean_n = tally["clean"][name]["n"]
        return {
            "precision": tp / (tp + fp) if tp + fp else 0.0,
            "recall": tp / (tp + fn) if tp + fn else 0.0,
            "false_hits_per_1000_clean": 1000 * tally["clean"][name]["fp"] / clean_n,
            "by_query": {
                k: f"{v[name]['hit']}/{v[name]['n']}" for k, v in tally.items()
            },
        }

    out = {
        "component": "#8 blacklist",
        "part": args.part,
        "listed": LISTED,
        "clean_applicants": tally["clean"]["ours"]["n"],
        "ours": summary("ours"),
        "b2_exact": summary("b2"),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out))  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
