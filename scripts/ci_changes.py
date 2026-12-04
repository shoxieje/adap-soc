"""Classify tracked changes for the required CI jobs; reads paths, never file contents."""

import sys
from pathlib import PurePosixPath


def main() -> None:
    gates = dict.fromkeys(
        ("backend", "frontend", "integration", "compose", "train"), False
    )
    common = {
        "Makefile",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        ".pre-commit-config.yaml",
        ".gitattributes",
    }
    for path in sys.stdin.read().splitlines():
        if PurePosixPath(path).suffix == ".md":
            continue
        if path in common or path.startswith(".github/"):
            gates = dict.fromkeys(gates, True)
        elif path.startswith(("backend/", "eval/", "data/", "scripts/")):
            for gate in ("backend", "frontend", "integration"):
                gates[gate] = True
            if "/train" in path or path.startswith("backend/tests/train/"):
                gates["train"] = True
        elif path.startswith(("frontend/", "packages/")) or path in {
            "package.json",
            "bun.lock",
        }:
            gates["frontend"] = True
        elif path.startswith(("deploy/", "compose")) or path in {
            ".env.example",
            ".dockerignore",
        }:
            for gate in ("backend", "frontend", "integration", "compose"):
                gates[gate] = True
        elif PurePosixPath(path).suffix in {
            ".py",
            ".sh",
            ".toml",
            ".yml",
            ".yaml",
            ".ts",
            ".tsx",
            ".json",
        }:
            gates = dict.fromkeys(gates, True)
    for gate, enabled in gates.items():
        print(f"{gate}={str(enabled).lower()}")


if __name__ == "__main__":
    main()
