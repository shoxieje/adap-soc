"""S-13: the LLM layer cannot import policy, risk internals or anything that writes a Decision.

The contracts live in backend/pyproject.toml under [tool.importlinter] and are checked by
import-linter. This test runs it so that `pytest` alone catches a violation.
"""

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def test_the_legacy_agent_outside_the_import_boundary_stays_gone() -> None:
    """INC-002: `backend/Proj_test` ran an agent outside `ekyc`, so import-linter never saw
    it, and an OCR or liveness `error` could still come out GREEN."""
    legacy = [
        BACKEND / "Proj_test" / "agent.py",
        BACKEND / "Proj_test" / "registration.py",
    ]
    assert [str(p.relative_to(BACKEND)) for p in legacy if p.exists()] == []


def test_import_contracts_hold() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "from importlinter.cli import lint_imports_command; lint_imports_command()",
            "--config",
            str(BACKEND / "pyproject.toml"),
            "--no-cache",
        ],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
