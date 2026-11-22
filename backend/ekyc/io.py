"""Shared I/O helpers: streaming SHA-256 checksums and write-once file creation."""

import hashlib
from pathlib import Path


def file_sha256(path: Path, *, chunk_size: int = 1 << 20) -> str:
    """Compute SHA-256 hex digest of `path` using bounded streaming reads."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def write_once(path: Path, content: str | bytes, *, encoding: str = "utf-8") -> None:
    """Write `content` only if `path` does not exist yet (atomic exclusive create).

    Raises `FileExistsError` naming `"frozen"` when `path` is already present.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if isinstance(content, bytes):
            with path.open("xb") as f:
                f.write(content)
        else:
            with path.open("x", encoding=encoding, newline="\n") as f:
                f.write(content)
    except FileExistsError:
        raise FileExistsError(
            f"{path} is frozen: refusing to overwrite an existing artifact"
        ) from None
