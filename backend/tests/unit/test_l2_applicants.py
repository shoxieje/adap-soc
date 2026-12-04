"""The reproducible v1.0 onboarding input has all 500 labelled synthetic cases."""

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


def _run_subset(tmp_path: Path, attack_types: list[str]) -> str:
    root = Path(__file__).resolve().parents[3]
    generated = tmp_path / "generated.json"
    subprocess.run(
        [sys.executable, str(root / "data/gen_applicants.py"), str(generated)],
        check=True,
    )
    dataset = json.loads(generated.read_text(encoding="utf-8"))
    dataset["version"] = "applicants-test-mini"
    dataset["applicants"] = [
        next(row for row in dataset["applicants"] if row["attack_type"] == kind)
        for kind in attack_types
    ]
    manifest = tmp_path / "mini.json"
    manifest.write_text(json.dumps(dataset), encoding="utf-8")
    output = tmp_path / "report"
    completed = subprocess.run(
        [
            sys.executable,
            str(root / "eval/run_batch.py"),
            "--manifest",
            str(manifest),
            "--output",
            str(output),
            "--allow-partial",
        ],
        check=False,
        cwd=root / "backend",
    )
    assert (
        completed.returncode == 1
    )  # no captures: admission blocks the labelled checks
    return (output / "report.md").read_text(encoding="utf-8")


def test_runner_writes_a_honest_markdown_report(tmp_path: Path) -> None:
    report = _run_subset(tmp_path, ["genuine"])
    assert "**1 synthetic applicants**" in report
    assert "Audit chain: verified (1 events)" in report
    assert "not the strict final L2" in report


def test_blocked_checks_do_not_make_prompt_injection_caught(tmp_path: Path) -> None:
    report = _run_subset(tmp_path, ["prompt_injection", "blacklist"])
    assert "| prompt_injection | not measurable |" in report
    assert "| blacklist | not measurable |" in report


def test_a_set_without_genuine_rows_still_reports(tmp_path: Path) -> None:
    report = _run_subset(tmp_path, ["blacklist"])
    assert "Genuine false escalation: 0/0 (n/a;" in report
