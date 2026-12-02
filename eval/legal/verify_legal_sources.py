"""Download, hash, re-split, and check page anchors for every legal corpus node.

    uv run --directory backend python ../eval/legal/verify_legal_sources.py

Requires Poppler. The generated report retains the hand-checked sample at the end.
"""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.chatbot.legal_corpus import load_corpus  # noqa: E402
from scripts.legal import ingest_legal_texts as ingest  # noqa: E402

REPORT = HERE / "verify-report.md"
MANUAL_SECTION = "## Đối chiếu thủ công"


def _check_anchor(row: dict[str, Any], pages: list[str]) -> bool:
    page_number = row["source_page"]
    if not 1 <= page_number <= len(pages):
        return False
    page = pages[page_number - 1]
    if row["kind"] in {"clause", "point"}:
        label = row["label"].split()[-1]
        mark = "." if row["kind"] == "clause" else ")"
        start = re.escape(" ".join(row["text"].split()[:6]))
        # The text extraction may attach a superscript to the provision label.
        return (
            re.search(rf"(?m)^\s*{re.escape(label + mark)}\d* {start}", page)
            is not None
        )
    if row["kind"] == "document":
        return row["heading"].casefold() in ingest.normalized(page).casefold()
    label = row["label"] + ("." if row["kind"] == "article" else "")
    words = row["heading"].split()[:6]
    return (
        re.search(
            rf"(?m)^\s*{re.escape(label)}\d*\s+{r'\s+'.join(map(re.escape, words))}(?:\d+)?(?:\W|$)",
            page,
        )
        is not None
    )


def _check_document(doc: dict[str, Any], rows: list[dict[str, Any]]) -> list[str]:
    source = next(source for source in ingest.SOURCES if source.doc_id == doc["doc_id"])
    with urllib.request.urlopen(
        urllib.request.Request(doc["url"], headers={"User-Agent": ingest.USER_AGENT}),
        timeout=120,
    ) as response:
        data = response.read()
    sha256 = hashlib.sha256(data).hexdigest()
    if sha256 != doc["source_sha256"]:
        return [f"sha256 lệch: `{sha256}`"]
    with tempfile.TemporaryDirectory() as scratch:
        pdf = Path(scratch) / "source.pdf"
        pdf.write_bytes(data)
        raw = ingest.page_text(pdf)
        rebuilt, parsed = ingest.build(
            source, raw, ingest.bold_lines(pdf), sha256, doc["retrieved_at"]
        )
    # Validate all columns, including ordering, parent, text, dates and URLs.
    errors = []
    if rebuilt != doc:
        errors.append("siêu dữ liệu văn bản không khớp")
    if rows != parsed:
        expected = {row["ref"]: row for row in parsed}
        actual = {row["ref"]: row for row in rows}
        changed = [
            ref
            for ref in sorted(actual.keys() | expected.keys())
            if actual.get(ref) != expected.get(ref)
        ]
        errors.append(
            f"cây tách lại khác: {', '.join(changed) if changed else 'thứ tự'}"
        )
    pages = [
        "\n".join(ingest.normalized(line) for line in page.splitlines())
        for page in raw.split("\f")
    ]
    errors.extend(
        f"{row['ref']}: không khớp mốc trang {row['source_page']}"
        for row in rows
        if not _check_anchor(row, pages)
    )
    return errors


def verify() -> tuple[list[str], bool]:
    load_corpus()
    corpus = json.loads(ingest.CORPUS.read_text(encoding="utf-8"))
    now = datetime.now(UTC).isoformat(timespec="seconds")
    poppler = subprocess.run(
        ["pdftotext", "-v"], capture_output=True, text=True, check=True
    )
    version = (poppler.stdout + poppler.stderr).splitlines()[0]
    lines = [
        "# Kiểm chứng kho luật với nguồn chính thức",
        "",
        f"Chạy lúc {now} (UTC) với {version}. Tải lại từng PDF chính thức, so SHA-256, "
        "tách lại toàn bộ cây và so từng trường theo thứ tự nguồn. Với mỗi nút, kiểm tra "
        "tiêu đề hoặc nhãn và từ đầu tiên trên chính trang PDF được trích dẫn.",
        "",
        "| Văn bản | Điều | Nút | SHA-256 khớp | Kết quả |",
        "| --- | ---: | ---: | --- | --- |",
    ]
    all_ok = True
    for doc in corpus["documents"]:
        rows = [row for row in corpus["nodes"] if row["doc_id"] == doc["doc_id"]]
        try:
            errors = _check_document(doc, rows)
        except (OSError, subprocess.CalledProcessError, ingest.IngestError) as failed:
            errors = [str(failed)]
        all_ok = all_ok and not errors
        verdict = "<br>".join(errors) if errors else "Khớp cây và tất cả mốc trang"
        linked_doc = f"[{doc['doc_number']}]({doc['url']})"
        lines.append(
            f"| {linked_doc} | {doc['articles_in_document']} | {len(rows)} | "
            f"`{doc['source_sha256']}` | {verdict} |"
        )

    counts = Counter(row["kind"] for row in corpus["nodes"])
    lines.extend(
        [
            "",
            f"**Kết quả {'đạt' if all_ok else 'có sai lệch'}**. "
            f"{counts['document']} văn bản, {counts['chapter']} chương, {counts['section']} mục, "
            f"{counts['article']} điều, {counts['clause']} khoản và {counts['point']} điểm "
            f"({sum(counts.values())} nút).",
        ]
    )
    return lines, all_ok


def main() -> int:
    lines, ok = verify()
    previous = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
    if MANUAL_SECTION in previous:
        lines.extend(
            ["", MANUAL_SECTION + previous.split(MANUAL_SECTION, 1)[1].rstrip()]
        )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(next(line for line in lines if line.startswith("**Kết quả")))  # noqa: T201
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
