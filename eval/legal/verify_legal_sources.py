"""Re-check the legal texts in the database against their official sources. Evaluation only:
not part of the app, of `make check` or of any runtime.

    uv run --directory backend python ../eval/legal/verify_legal_sources.py \\
        --database-url postgresql+psycopg://USER:PASSWORD@localhost:5432/app

(`--database-url` defaults to the `DATABASE_URL` environment variable.) For each
`legal_document` row it downloads the `url` again and compares its sha256 with
`source_sha256`. It then reads the text again with the ingest's own parser
(`backend/scripts/legal/ingest_legal_texts.py`, which needs `pdftotext`) and compares every
`legal_article` row of the document word for word: heading, text and effective date, and
whether a row is missing or extra. It writes `eval/legal/verify-report.md` and exits 1 when
anything differs or a source could not be read.
"""

import argparse
import hashlib
import importlib.util
import os
import sys
import tempfile
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

from sqlalchemy import create_engine, text

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
INGEST = REPO / "backend" / "scripts" / "legal" / "ingest_legal_texts.py"
REPORT = HERE / "verify-report.md"
COMPARED = ("heading", "text", "effective_from")


def _ingest() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ingest_legal_texts", INGEST)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fetch(url: str, user_agent: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=120) as response:
        data: bytes = response.read()
    return data


def _database(url: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if url.startswith("postgresql://"):  # the app's driver, psycopg 3
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    engine = create_engine(url)
    with engine.connect() as conn:
        docs = [
            dict(r._mapping)
            for r in conn.execute(text("SELECT * FROM legal_document ORDER BY issued"))
        ]
        rows = [
            dict(r._mapping)
            for r in conn.execute(text("SELECT * FROM legal_article ORDER BY ref"))
        ]
    engine.dispose()
    return docs, rows


def verify(database_url: str) -> tuple[list[str], bool]:
    """The report's lines, and whether everything matched."""
    ingest = _ingest()
    sources = {s.doc_id: s for s in ingest.SOURCES}
    docs, rows = _database(database_url)
    started = datetime.now(UTC).isoformat(timespec="seconds")
    lines = [
        "# Kiểm chứng CSDL điều luật với nguồn chính thức",
        "",
        f"Chạy lúc {started} (UTC) bằng `eval/legal/verify_legal_sources.py`: tải lại "
        "từng `legal_document.url`, so sha256, tách lại bằng chính bộ tách của "
        "`backend/scripts/legal/ingest_legal_texts.py` và so nguyên văn từng dòng "
        "`legal_article` (tiêu đề, nội dung, ngày hiệu lực).",
        "",
        "## Văn bản",
        "",
        "| doc_id | số hiệu | sha256 trong CSDL | sha256 tải lại | kết quả |",
        "| --- | --- | --- | --- | --- |",
    ]
    article_lines = [
        "",
        "## Từng điều",
        "",
        "| ref | tiêu đề | ký tự | dòng đã so (điều, khoản, điểm) | kết quả |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    all_ok = True
    for doc in docs:
        doc_id = doc["doc_id"]
        mine = [r for r in rows if r["doc_id"] == doc_id]
        try:
            data = _fetch(doc["url"], ingest.USER_AGENT)
        except OSError as failed:
            all_ok = False
            lines.append(
                f"| {doc_id} | {doc['doc_number']} | `{doc['source_sha256'][:12]}…` | "
                f"— | không tải được: {failed} |"
            )
            continue
        now = hashlib.sha256(data).hexdigest()
        same_file = now == doc["source_sha256"]
        with tempfile.TemporaryDirectory() as scratch:
            pdf = Path(scratch) / "source.pdf"
            pdf.write_bytes(data)
            _, parsed = ingest.build(
                sources[doc_id],
                ingest.pdf_text(pdf),
                now,
                str(doc["retrieved_at"]),
            )
        expected = {r["ref"]: r for r in parsed}
        stored = {r["ref"]: r for r in mine}
        missing = sorted(set(expected) - set(stored))
        extra = sorted(set(stored) - set(expected))
        doc_ok = same_file and not missing and not extra
        for ref, row in expected.items():
            if row["clause"] is not None:
                continue
            family = [x for x in expected if x == ref or x.startswith(f"{ref}/")]
            diffs = [
                f"{x}.{field}"
                for x in family
                if x in stored
                for field in COMPARED
                if str(stored[x][field]) != str(expected[x][field])
            ]
            gone = [x for x in family if x not in stored]
            ok = not diffs and not gone
            doc_ok = doc_ok and ok
            verdict = "khớp" if ok else "lệch: " + ", ".join(gone + diffs)
            article_lines.append(
                f"| `{ref}` | {row['heading']} | {len(row['text'])} | {len(family)} | "
                f"{verdict} |"
            )
        all_ok = all_ok and doc_ok
        notes = []
        if not same_file:
            notes.append("file nguồn đã đổi")
        if missing:
            notes.append(f"thiếu trong CSDL: {', '.join(missing)}")
        if extra:
            notes.append(f"thừa trong CSDL: {', '.join(extra)}")
        lines.append(
            f"| {doc_id} | {doc['doc_number']} | `{doc['source_sha256'][:12]}…` | "
            f"`{now[:12]}…` | {'khớp' if doc_ok else 'lệch'}"
            f"{': ' + '; '.join(notes) if notes else ''} |"
        )
    summary = (
        f"**Kết quả: {'mọi văn bản và mọi dòng khớp nguồn chính thức' if all_ok else 'có chỗ lệch'}** "
        f"({len(docs)} văn bản, {len(rows)} dòng trong CSDL)."
    )
    return [*lines, *article_lines, "", summary, ""], all_ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.database_url:
        parser.error("--database-url or DATABASE_URL is needed")
    lines, ok = verify(args.database_url)
    REPORT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(lines[-2])  # noqa: T201 (CLI output)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
