"""S-13: the LLM layer cannot import policy, risk internals or anything that writes a Decision.

The contracts live in backend/pyproject.toml under [tool.importlinter] and are checked by
import-linter. This test runs it so that `pytest` alone catches a violation.
"""

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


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
