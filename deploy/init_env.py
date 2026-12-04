"""Create deployment credentials once, without exposing them in terminal output."""

import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "deploy/.env"
    template = (ROOT / "deploy/.env.example").read_text()
    for key in (
        "SECRET_KEY",
        "FIRST_SUPERUSER_PASSWORD",
        "POSTGRES_PASSWORD",
        "IMAGE_STORE_KEY",
    ):
        template = template.replace(
            f"{key}=changethis", f"{key}={secrets.token_urlsafe(48)}"
        )
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(f"{target} already exists; keeping its credentials.", file=sys.stderr)
        return 1
    with os.fdopen(fd, "w") as stream:
        stream.write(template)
    print(
        f"Created {target} with private permissions; edit the deployment settings there."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
