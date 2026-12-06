"""Run every L1 benchmark (eval-plan §2) for one part.

    uv run --directory backend python ../eval/l1/run_all.py --part val --out ../eval/reports/<run_id>/l1

`val` is the rehearsal: validation rows, validation identities, nothing sealed is read. At the
final checkpoint `test` switches each benchmark to its test split where it has one. Each
benchmark runs in its own process (torch, onnxruntime and XGBoost do not share one well); its
JSON and log land in `--out`, and `runs.json` lists what ran. A benchmark whose data is not on
this machine, or that has no harness, is recorded as a gap, never as a pass.
"""

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
L1 = ROOT / "eval" / "l1"
UV = ["uv", "run", "--directory", str(ROOT / "backend")]
MANIFESTS = ROOT / "data" / "manifests"


@dataclass(frozen=True)
class Step:
    name: str
    cmd: list[str] | None  # None: no harness in this repository
    needs: list[Path] = field(default_factory=list)
    stdout: Path | None = None  # where the benchmark prints its JSON, when it prints it
    gap: str = "no harness in this repository"  # why a step without cmd does not run


def steps(part: str, out: Path, doc_data: Path, vi_faces: Path) -> list[Step]:
    py = [*UV, "python"]

    def own(name: str, *extra: str, arrow: bool = False) -> list[str]:
        runner = [*UV, "--with", "pyarrow", "python"] if arrow else py
        return [*runner, str(L1 / f"{name}.py"), "--part", part, *extra]

    # AML's test result is not run here: it opens once through ekyc.registry.read_sealed (D-038).
    aml = (
        [*py, str(L1 / "aml.py"), "--part", part, "--out", str(out / "aml")]
        if part == "val"
        else None
    )
    s = [
        Step("aml", aml, [ROOT / "data" / "raw" / "ibm-aml"],
             gap="sealed test result: opens through ekyc.registry.read_sealed (D-038)"),
        Step("forgery", own("forgery", "--out", str(out / "forgery.json"))),
        Step("person", own("person", "--out", str(out / "person.json"), "--vi-faces", str(vi_faces), arrow=True),
             [ROOT / "data" / "raw" / "golden"]),
        Step("ocr", own("ocr", "--out", str(out / "ocr.json"))),
        Step("blacklist", own("blacklist", "--out", str(out / "blacklist.json"))),
        Step("cccd_rules", [*UV, "pytest", "tests/unit/test_cccd_rules.py", "-q",
                            f"--junitxml={out / 'cccd_rules.xml'}"]),
        # faces: validation identities are L1's test role (D-029, D-044), at either part
        Step("face_vi", [*py, str(L1 / "face_match.py"), "--faces", str(vi_faces),
                         "--split", str(MANIFESTS / "face-celeb-vi-split-v1.json")],
             [vi_faces], out / "face_vi.json"),
        Step("face_lfw", [*py, str(L1 / "face_match.py"),
                          "--fixes", str(MANIFESTS / "lfw-label-fixes-v1.json")],
             [ROOT / "data" / "raw" / "lfw"], out / "face_lfw.json"),
    ]  # fmt: skip
    if part == "val":
        s += [
            Step("document_type", [*py, str(L1 / "document_type.py"),
                                   "--manifest", str(MANIFESTS / "document-type-v4-development.csv"),
                                   "--data-root", str(doc_data / "document-type-v4"),
                                   "--out", str(out / "document_type.json")],
                 [doc_data / "document-type-v4"]),
            Step("document_quality", [*py, str(L1 / "document_quality.py"),
                                      "--data-root", str(doc_data / "document-quality-v5-development-r02"),
                                      "--out", str(out / "document_quality")],
                 [doc_data / "document-quality-v5-development-r02"]),
        ]  # fmt: skip
    s += [
        Step(name, None, [ROOT / "data" / "raw" / folder])
        for name, folder in (
            ("paysim", "paysim"),
            ("ieee_cis", "ieee-cis"),
            ("elliptic", "elliptic"),
        )
    ]
    return s


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=["val", "test"], default="val")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--doc-data",
        type=Path,
        default=ROOT / "data" / "generated",
        help="the folder holding document-type-v4 and document-quality-v5-*",
    )
    parser.add_argument(
        "--vi-faces", type=Path, default=ROOT / "data" / "raw" / "face-celeb-vi"
    )
    parser.add_argument("--only", nargs="*", help="run these benchmarks only")
    args = parser.parse_args()  # fmt: skip
    args.out.mkdir(parents=True, exist_ok=True)
    runs: list[dict[str, object]] = []
    for step in steps(args.part, args.out, args.doc_data, args.vi_faces):
        if args.only and step.name not in args.only:
            continue
        missing = [str(p) for p in step.needs if not p.exists()]
        if missing or step.cmd is None:
            why = missing or [step.gap]
            runs.append({"name": step.name, "status": "gap", "missing": why})
            print(f"{step.name}: gap ({', '.join(why)})", flush=True)  # noqa: T201
            continue
        t0 = time.monotonic()
        stdout = step.stdout or args.out / f"{step.name}.stdout"
        with (args.out / f"{step.name}.log").open("w") as err, stdout.open("w") as so:
            code = subprocess.run(
                step.cmd, stdout=so, stderr=err, cwd=ROOT / "backend"
            ).returncode
        seconds = round(time.monotonic() - t0, 1)
        status = "ok" if code == 0 else "failed"
        runs.append(
            {"name": step.name, "status": status, "exit_code": code, "seconds": seconds}
        )
        print(f"{step.name}: exit {code} in {seconds:.0f} s", flush=True)  # noqa: T201
    record = (
        args.out / "runs.json"
    )  # a rerun of some benchmarks replaces only their entries
    if record.exists() and json.loads(record.read_text())["part"] == args.part:
        done = {r["name"] for r in runs}
        runs = [
            r for r in json.loads(record.read_text())["runs"] if r["name"] not in done
        ] + runs
    record.write_text(json.dumps({"part": args.part, "runs": runs}, indent=2) + "\n")
    return int(any(r["status"] == "failed" for r in runs))


if __name__ == "__main__":
    sys.exit(main())
