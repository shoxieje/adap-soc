"""Fetch bounded IDNet subsets for DOC-1: ALB development, CA unseen-family test.

Both are synthetic public research documents, CC0. Only selected positive-document
entries are read by HTTP ranges; the multi-gigabyte archives are not downloaded.
Test images are prepared and hashed, never scored here. Source attribution travels
with the training/test packages. Existing files are checksum-verified on resume.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

from forgery import RemoteZip, _fetch_entries

ROOT = Path(__file__).resolve().parents[1] / "raw" / "document-type-extra"
RECORD = "https://zenodo.org/records/13854897"
SOURCES = {"ALB": (400, "development"), "CA": (200, "test_unseen_family")}


def download(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for family, (limit, role) in SOURCES.items():
        index = root / f"{family}.json"
        if index.exists():
            manifest = json.loads(index.read_text())
            if all(
                hashlib.sha256((root / r["path"]).read_bytes()).hexdigest()
                == r["sha256"]
                for r in manifest["images"]
            ):
                print(
                    f"{family}: verified {len(manifest['images'])} existing images",
                    flush=True,
                )
                continue
            raise ValueError(f"{family}: existing subset checksum mismatch")
        url = f"{RECORD}/files/{family}.zip?download=1"
        archive = RemoteZip([url])
        entries = [
            e
            for e in archive.entries()
            if "/positive/" in e.name.lower()
            and Path(e.name).suffix.lower() in {".png", ".jpg"}
            and ".." not in PurePosixPath(e.name).parts
            and not e.name.startswith("/")
        ]
        entries.sort(key=lambda e: e.offset)
        selected = entries[:limit]
        if len(selected) != limit:
            raise ValueError(
                f"{family}: expected {limit} positive documents, found {len(selected)}"
            )
        dest = root / family
        _fetch_entries(archive, selected, dest)
        rows = []
        for entry in selected:
            path = dest.joinpath(*PurePosixPath(entry.name).parts)
            match = re.match(r"(generated(?:\.photos)?(?:_v\d+)?_\d+)", path.stem)
            if match is None:
                raise ValueError("unrecognized IDNet identity key")
            rows.append(
                {
                    "path": path.relative_to(root).as_posix(),
                    "document_id": f"idnet:{family}:{match[1]}",
                    "portrait_id": f"idnet:{match[1]}",
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "archive_entry": entry.name,
                }
            )
        manifest = {
            "source": "IDNet",
            "record": RECORD,
            "archive": url,
            "license": "CC0-1.0",
            "family": family,
            "role": role,
            "archive_bytes": archive.total,
            "whole_archive_checksum_verified": False,
            "images": rows,
        }
        with index.open("x") as f:
            f.write(json.dumps(manifest, indent=2) + "\n")
        print(f"{family}: prepared {len(rows)} images; role={role}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT)
    args = parser.parse_args()
    download(args.out)
