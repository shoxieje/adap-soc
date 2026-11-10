#!/usr/bin/env python3
"""Fail if a commit message or PR description carries AI attribution (AGENTS.md, hard rule).

Usage: check-no-ai-attribution.py FILE [FILE ...]
Used by the commit-msg hook (.pre-commit-config.yaml) and by CI on every PR's commits and body.
"""

import re
import sys

PATTERN = re.compile(
    r"co-authored-by:.*(claude|anthropic|openai|codex|chatgpt|gpt-|copilot|cursor|gemini|devin|aider)"
    r"|generated (with|by) .*(claude|codex|chatgpt|copilot|cursor|gemini|\bai\b)",
    re.IGNORECASE,
)


def main(paths: list[str]) -> int:
    found = False
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as f:
            for number, line in enumerate(f, 1):
                if PATTERN.search(line):
                    print(f"{path}:{number}: AI attribution is not allowed: {line.strip()}")
                    found = True
    if found:
        print("Remove the line(s) above. See AGENTS.md: commits and PRs carry no AI attribution.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
