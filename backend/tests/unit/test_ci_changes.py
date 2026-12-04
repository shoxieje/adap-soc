"""CI keeps required checks green while avoiding work unrelated to a change."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def changes(*paths: str) -> dict[str, str]:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/ci_changes.py")],
        input="\n".join(paths),
        capture_output=True,
        text=True,
        check=True,
    )
    return dict(line.split("=", 1) for line in result.stdout.splitlines())


def test_documentation_only_changes_skip_code_and_database_work() -> None:
    assert set(changes("docs/tech/architecture.md", "README.md").values()) == {"false"}


def test_frontend_changes_do_not_start_database_or_install_python() -> None:
    result = changes("frontend/src/routes/_layout/home.tsx")
    assert result["frontend"] == "true"
    assert result["backend"] == result["integration"] == result["train"] == "false"


def test_backend_contracts_check_both_languages_and_the_api() -> None:
    result = changes("backend/ekyc/contracts/check.py")
    assert result["backend"] == result["frontend"] == result["integration"] == "true"
    assert result["train"] == "false"


def test_workflow_changes_exercise_every_gate() -> None:
    assert set(changes(".github/workflows/check.yml").values()) == {"true"}
