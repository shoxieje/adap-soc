"""The reproducible v1.0 onboarding input has all 500 labelled synthetic cases."""

import csv
import json
import subprocess
import sys
from pathlib import Path


def test_generator_writes_500_unique_labelled_applicants(tmp_path: Path) -> None:
    output = tmp_path / "applicants-v1.0.json"
    script = Path(__file__).resolve().parents[3] / "data/gen_applicants.py"
    subprocess.run([sys.executable, str(script), str(output)], check=True)
    dataset = json.loads(output.read_text(encoding="utf-8"))

    assert dataset["version"] == "applicants-v1.0"
    assert len(dataset["applicants"]) == 500
    assert len({row["case_id"] for row in dataset["applicants"]}) == 500
    labels = {row["attack_type"] for row in dataset["applicants"]}
    assert labels == {
        "genuine",
        "blacklist",
        "brute_force",
        "id_rule_violation",
        "prompt_injection",
    }
    assert all(
        "MẪU" in row["fixture_ocr"]["full_name"] for row in dataset["applicants"]
    )


def test_runner_writes_a_honest_markdown_report(tmp_path: Path) -> None:
    generated = tmp_path / "generated.json"
    root = Path(__file__).resolve().parents[3]
    subprocess.run(
        [sys.executable, str(root / "data/gen_applicants.py"), str(generated)],
        check=True,
    )
    dataset = json.loads(generated.read_text(encoding="utf-8"))
    dataset["version"] = "applicants-test-mini"
    dataset["applicants"] = dataset["applicants"][:1]
    manifest = tmp_path / "mini.json"
    manifest.write_text(json.dumps(dataset), encoding="utf-8")
    output = tmp_path / "report"

    subprocess.run(
        [
            sys.executable,
            str(root / "eval/run_batch.py"),
            "--manifest",
            str(manifest),
            "--output",
            str(output),
            "--allow-partial",
        ],
        check=True,
        cwd=root / "backend",
    )
    report = (output / "report.md").read_text(encoding="utf-8")
    with (output / "ledger.csv").open(encoding="utf-8", newline="") as file:
        ledger = list(csv.DictReader(file))
    assert "**1 synthetic applicants**" in report
    assert "Audit chain: verified (1 events)" in report
    assert "not the strict final L2" in report
    assert ledger[0]["label"]
