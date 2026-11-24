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
