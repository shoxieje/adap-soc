"""Offline ingest of the legal texts the AML copilot cites: download, split, check, write.

Run by hand, never at runtime or in `make check`:

    uv run --directory backend python scripts/legal/ingest_legal_texts.py
    uv run --directory backend python scripts/legal/ingest_legal_texts.py --offline

It downloads each source from its official URL into `data/legal/raw/` (git-ignored), with
`sources.json` beside it (url, sha256, retrieved_at); `--offline` reuses those files. It reads
the text with xpdf's `pdftotext` 4.x (`PDFTOTEXT` or PATH; not Poppler's), splits the asked
articles into article, clause (khoản) and point (điểm) rows, and writes
`data/manifests/legal-corpus-v1.json`, the file `app.chatbot.legal_corpus` seeds the database
from. It prints one line per article.

The checks, each fatal:
- the document's number, date and effective date are in its text (`evidence`);
- the articles are found in the document's own order, Điều 1 onwards, with no gap, and
  there are as many as the document has (`article_count`);
- every asked article's heading is exactly the expected one (`articles`);
- in the consolidated law, every footnote (1..N) is found once, its marker in order.

A footnote of the consolidated law ("Điều này được sửa đổi, bổ sung ..., có hiệu lực kể từ
ngày ...") dates the wording it marks: a row's `effective_from` is the latest of the
document's and of the footnotes in its own text or its labels.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.request
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
RAW = REPO / "data" / "legal" / "raw"
CORPUS = REPO / "data" / "manifests" / "legal-corpus-v1.json"
CORPUS_VERSION = 1
USER_AGENT = "agentic-ekyc-legal-ingest/1"

POINTS = "abcdđeghiklmnopqrstuvxy"  # the Vietnamese order of điểm letters
SENTINEL = "\x00"
_FOOTNOTE_START = r"(?:Khoản|Điều|Điểm|Mục|Chương|Cụm từ|Luật số|Tên)\b"
_FOOTNOTE_LINE = re.compile(rf"^(\d{{1,3}}) (?={_FOOTNOTE_START})(.*)$")
_DROP_LINE = re.compile(r"^(?:\d{1,3}|CÔNG BÁO/Số .*|Người ký: .*)$")
_ARTICLE = re.compile(rf"Điều (\d+)([a-z]?)\.(?= |{SENTINEL})")
_EFFECTIVE = re.compile(r"có hiệu lực kể từ ngày (\d{1,2}) tháng (\d{1,2}) năm (\d{4})")
_TAIL_HEADING = re.compile(r"\s+(?:Chương [IVXLC]+|Mục \d+)\b(.*)$")


@dataclass(frozen=True)
class Source:
    doc_id: str
    doc_number: str
    title: str
    issuer: str
    issued: date
    effective_from: date
    status_note: str
    amended_by: str | None
    replaced: str | None
    url: str
    version_label: str
    articles: dict[str, str]  # article label -> its heading, exactly
    evidence: tuple[str, ...]  # text the document must contain
    article_count: int  # every article of the document, added ones (33a) included
    footnotes: bool = False
    end_marker: str | None = None  # where the last article ends (before the signature)


SOURCES: tuple[Source, ...] = (
    Source(
        doc_id="LPCRT_2022",
        doc_number="14/2022/QH15",
        title="Luật Phòng, chống rửa tiền",
        issuer="Quốc hội",
        issued=date(2022, 11, 15),
        effective_from=date(2023, 3, 1),
        status_note=(
            "Văn bản hợp nhất số 159/2026/VBHN-LQ-VPQH ngày 28/9/2026 của Văn phòng Quốc "
            "hội: Luật số 14/2022/QH15 được sửa đổi, bổ sung bởi Luật số 23/2026/QH16 "
            "(hiệu lực từ 01/12/2026)."
        ),
        amended_by="23/2026/QH16",
        replaced="07/2012/QH13",
        url="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf",
        version_label="VBHN 159/2026/VBHN-LQ-VPQH",
        articles={
            "25": "Báo cáo giao dịch có giá trị lớn phải báo cáo",
            "26": "Báo cáo giao dịch đáng ngờ",
            "27": "Các dấu hiệu đáng ngờ cơ bản",
            "28": "Dấu hiệu đáng ngờ trong lĩnh vực ngân hàng",
            "29": "Dấu hiệu đáng ngờ trong lĩnh vực trung gian thanh toán",
            "30": "Dấu hiệu đáng ngờ trong lĩnh vực kinh doanh bảo hiểm nhân thọ",
            "31": "Dấu hiệu đáng ngờ trong lĩnh vực chứng khoán",
            "32": "Dấu hiệu đáng ngờ trong lĩnh vực kinh doanh trò chơi có thưởng",
            "33": "Dấu hiệu đáng ngờ trong lĩnh vực kinh doanh bất động sản",
            "33a": "Dấu hiệu đáng ngờ trong lĩnh vực tài sản mã hóa",
        },
        evidence=(
            "Số: 159 /2026/VBHN-LQ-VPQH",
            "Luật Phòng, chống rửa tiền số 14/2022/QH15 ngày 15 tháng 11 năm 2022",
            "có hiệu lực kể từ ngày 01 tháng 3 năm 2023",
            "Luật số 23/2026/QH16",
            "Luật Phòng, chống rửa tiền số 07/2012/QH13 hết hiệu lực",
        ),
        article_count=68,  # Điều 1-66, 33a and 48a
        footnotes=True,
    ),
    Source(
        doc_id="TT27_2025",
        doc_number="27/2025/TT-NHNN",
        title="Thông tư hướng dẫn thực hiện một số điều của Luật Phòng, chống rửa tiền",
        issuer="Ngân hàng Nhà nước Việt Nam",
        issued=date(2025, 9, 15),
        effective_from=date(2025, 11, 1),
        status_note="Bản gốc đăng Công báo số 1413 + 1414 ngày 30/9/2025.",
        amended_by=None,
        replaced="09/2023/TT-NHNN",
        url=(
            "https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2025/9/46268/"
            "59074-1-20251413-141427-2025-tt-nhnn.pdf"
        ),
        version_label="Công báo số 1413 + 1414/2025",
        articles={
            "7": "Chế độ báo cáo giao dịch đáng ngờ",
            "9": "Chế độ báo cáo giao dịch chuyển tiền điện tử",
        },
        evidence=(
            "Số: 27/2025/TT-NHNN",
            "Hà Nội, ngày 15 tháng 9 năm 2025",
            "có hiệu lực thi hành từ ngày 01 tháng 11 năm 2025",
            "Thông tư số 09/2023/TT-NHNN",
        ),
        article_count=13,
    ),
    Source(
        doc_id="QD11_2023",
        doc_number="11/2023/QĐ-TTg",
        title="Quyết định quy định mức giao dịch có giá trị lớn phải báo cáo",
        issuer="Thủ tướng Chính phủ",
        issued=date(2023, 4, 27),
        effective_from=date(2023, 12, 1),
        status_note="Bản gốc đăng Công báo số 693 + 694 ngày 10/5/2023.",
        amended_by=None,
        replaced="20/2013/QĐ-TTg",
        url=(
            "https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2023/4/39262/"
            "44602-1-2023693-69411-2023-qd-ttg.pdf"
        ),
        version_label="Công báo số 693 + 694/2023",
        articles={
            "1": "Phạm vi điều chỉnh",
            "2": "Đối tượng áp dụng",
            "3": "Mức giao dịch có giá trị lớn phải báo cáo",
            "4": "Hiệu lực thi hành",
        },
        evidence=(
            "Số: 11/2023/QĐ-TTg",
            "Hà Nội, ngày 27 tháng 4 năm 2023",
            "có hiệu lực thi hành từ ngày 01 tháng 12 năm 2023",
            "thay thế Quyết định số 20/2013/QĐ-TTg",
        ),
        article_count=4,
        end_marker="./.",
    ),
)


class IngestError(Exception):
    """A check failed: the corpus is not written."""


# ---- the text ---------------------------------------------------------------------------


def clean(text: str, *, footnotes: bool) -> tuple[str, dict[int, str]]:
    """The body as one line, footnote markers as sentinels, and the footnotes by number.

    Page numbers, gazette headers and the signature line go. In the consolidated law the
    footnotes close each page: from the line that opens the next footnote (`<n> Khoản này
    ...`), the rest of the page is footnotes, and one line may hold the end of one and the
    start of the next. Each marker in the body becomes `\\x00<n>\\x00`.
    """
    text = unicodedata.normalize("NFC", text)
    body: list[str] = []
    notes: dict[int, str] = {}
    for page in text.split("\f"):
        lines = [" ".join(raw.split()) for raw in page.split("\n")]
        lines = [line for line in lines if line and not _DROP_LINE.match(line)]
        start = len(lines)
        if footnotes:
            start = next(
                (
                    i
                    for i, line in enumerate(lines)
                    if (found := _FOOTNOTE_LINE.match(line))
                    and int(found[1]) == len(notes) + 1
                ),
                len(lines),
            )
        body.extend(lines[:start])
        if start < len(lines):
            notes.update(_footnotes(" ".join(lines[start:]), len(notes) + 1))
    joined = " ".join(body)
    if notes:
        joined = mark_footnotes(joined, sorted(notes))
    return joined, notes


def _footnotes(area: str, first: int) -> dict[int, str]:
    """The footnotes of one page's footnote area, numbered from `first` with no gap."""
    found: dict[int, str] = {}
    n, at = first, 0
    while True:
        nxt = re.compile(rf"(?:^|\s){n + 1} (?={_FOOTNOTE_START})").search(area, at + 1)
        end = nxt.start() if nxt else len(area)
        head = f"{n} "
        if not area[at:].lstrip().startswith(head):
            raise IngestError(f"footnote {n} expected at {area[at : at + 40]!r}")
        found[n] = area[at:end].strip()[len(head) :]
        if nxt is None:
            return found
        n, at = n + 1, nxt.start()


def mark_footnotes(text: str, numbers: list[int]) -> str:
    """Each footnote marker, in order, as a sentinel: the number glued to the end of a word
    with no digit or `/` in it (`ngờ12`, `HÀNH25`), to `)` or to `.` (`n)3`, `1.14`,
    `tiền.1`); `QH15` or `Điều 15` is not a marker."""
    out: list[str] = []
    at = 0
    for n in numbers:
        for found in re.finditer(rf"{n}(?=[\s.,;:]|$)", text[at:]):
            start = at + found.start()
            word = text[:start].rsplit(" ", 1)[-1]
            if word and (
                word[-1] in ")."
                or (word[-1].isalpha() and not re.search(r"[\d/]", word))
            ):
                break
        else:
            raise IngestError(f"marker of footnote {n} not found after position {at}")
        out.append(text[at:start])
        out.append(f"{SENTINEL}{n}{SENTINEL}")
        at = start + len(str(n))
    out.append(text[at:])
    return "".join(out)


def _key(label: str) -> tuple[int, str]:
    found = re.fullmatch(r"(\d+)([a-z]?)", label)
    if not found:
        raise IngestError(f"bad article label {label!r}")
    return int(found[1]), found[2]


def _follows(prev: tuple[int, str] | None, label: tuple[int, str]) -> bool:
    if prev is None:
        return label == (1, "")
    number, letter = prev
    next_letter = chr(ord(letter or "`") + 1)
    return label in {(number + 1, ""), (number, next_letter)}


def split_articles(text: str) -> list[tuple[str, str]]:
    """Every article in order, as (label, text after `Điều N. `).

    A heading counts when it is the next article (N + 1, or N with the next letter), starts
    the text or follows a sentence end or an upper-case heading, and is followed by an
    upper-case letter or `(`; a reference such as `tại Điều 26. ` is not one.
    """
    heads: list[tuple[str, int, int]] = []
    prev: tuple[int, str] | None = None
    for found in _ARTICLE.finditer(text):
        key = (int(found[1]), found[2])
        before = text[: found.start()].rstrip(" ")
        after = _plain(text[found.end() : found.end() + 12])[:1]
        last = before.split()[-1] if before else ""
        starts = (
            not before
            or before[-1] in ".;:)"
            or before.endswith(SENTINEL)
            or (len(last) >= 2 and last.isupper())
        )
        if _follows(prev, key) and starts and (after.isupper() or after == "("):
            heads.append((f"{found[1]}{found[2]}", found.start(), found.end()))
            prev = key
    if not heads:
        raise IngestError("no article found")
    out = []
    for i, (label, _start, end) in enumerate(heads):
        stop = heads[i + 1][1] if i + 1 < len(heads) else len(text)
        out.append((label, text[end:stop].strip()))
    return out


def _effective(notes: dict[int, str], numbers: list[int]) -> list[date]:
    found = []
    for n in numbers:
        m = _EFFECTIVE.search(notes[n])
        if m:
            found.append(date(int(m[3]), int(m[2]), int(m[1])))
    return found


def _notes_in(text: str) -> list[int]:
    return [int(n) for n in re.findall(rf"{SENTINEL}(\d+){SENTINEL}", text)]


def _plain(text: str) -> str:
    return " ".join(re.sub(rf"{SENTINEL}\d+{SENTINEL}", "", text).split())


def _labelled(
    text: str, labels: list[str], pattern: str
) -> list[tuple[str, str, list[int]]]:
    """`text` cut at its labels in order (`1.`, `2.` ... or `a)`, `b)` ...): each part's
    label, its text after the label, and the footnotes on the label itself. A label starts
    the text or follows `.`, `;` or `:`; the labels before the first are not there."""
    parts: list[tuple[str, int, int, list[int]]] = []
    at = 0
    for label in labels:
        found = re.compile(
            rf"(?:^|(?<=[.;:] )|(?<={SENTINEL} )){re.escape(label)}"
            rf"{pattern}((?:{SENTINEL}\d+{SENTINEL})?) "
        ).search(text, at)
        if found is None:
            break
        parts.append((label, found.start(), found.end(), _notes_in(found[1])))
        at = found.end()
    out = []
    for i, (label, _start, end, notes) in enumerate(parts):
        stop = parts[i + 1][1] if i + 1 < len(parts) else len(text)
        out.append((label, text[end:stop].strip(), notes))
    return out


def _ascii(point: str) -> str:
    return "dd" if point == "đ" else point


def article_rows(
    source: Source, label: str, raw: str, notes: dict[int, str]
) -> list[dict[str, Any]]:
    """The article, its clauses and their points, as corpus rows."""
    heading = source.articles[label]
    if source.end_marker and source.end_marker in raw:
        raw = raw[: raw.index(source.end_marker) + 1]
    tail = _TAIL_HEADING.search(raw)
    if tail and tail[1] == tail[1].upper():  # a chapter or section title, all capitals
        raw = raw[: tail.start()]
    if not _plain(raw).startswith(heading):
        raise IngestError(
            f"{source.doc_id} Điều {label}: heading {_plain(raw)[: len(heading) + 20]!r} "
            f"is not {heading!r}"
        )
    lead = re.match(rf"{SENTINEL}(\d+){SENTINEL}", raw)  # on `Điều N.` itself
    raw = raw[lead.end() :].strip() if lead else raw
    cut = 0
    for word in heading.split():
        cut = raw.index(word, cut) + len(word)
    glued = re.match(rf"{SENTINEL}(\d+){SENTINEL}", raw[cut:])
    head_notes = [int(x[1]) for x in (lead, glued) if x]
    body = raw[cut + (glued.end() if glued else 0) :].strip()
    base = max([source.effective_from, *_effective(notes, head_notes)])
    ref = f"{source.doc_id}/D{label}"

    def row(
        ref: str, text: str, when: date, clause: str | None, point: str | None
    ) -> dict[str, Any]:
        return {
            "ref": ref,
            "doc_id": source.doc_id,
            "article": label,
            "clause": clause,
            "point": point,
            "heading": heading,
            "text": _plain(text),
            "version_label": source.version_label,
            "effective_from": when.isoformat(),
            "effective_to": None,
        }

    rows = [
        row(ref, body, max([base, *_effective(notes, _notes_in(body))]), None, None)
    ]
    clauses = _labelled(body, [str(i) for i in range(1, 100)], r"\.")
    for clause, text, label_notes in clauses:
        when = max(
            [base, *_effective(notes, label_notes), *_effective(notes, _notes_in(text))]
        )
        clause_ref = f"{ref}/K{clause}"
        rows.append(row(clause_ref, text, when, clause, None))
        for point, ptext, pnotes in _labelled(text, list(POINTS), r"\)"):
            pwhen = max(
                [when, *_effective(notes, pnotes), *_effective(notes, _notes_in(ptext))]
            )
            rows.append(
                row(f"{clause_ref}/P{_ascii(point)}", ptext, pwhen, clause, point)
            )
    return rows


def build(
    source: Source, text: str, sha256: str, retrieved_at: str
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The document row and its asked articles' rows, every check passed."""
    flat = " ".join(unicodedata.normalize("NFC", text).split())
    for needed in source.evidence:
        if needed not in flat:
            raise IngestError(f"{source.doc_id}: {needed!r} is not in the text")
    body, notes = clean(text, footnotes=source.footnotes)
    articles = dict(split_articles(body))
    found = list(articles)
    expected_order = sorted(found, key=_key)
    if found != expected_order:
        raise IngestError(f"{source.doc_id}: articles out of order: {found}")
    if len(found) != source.article_count:
        raise IngestError(
            f"{source.doc_id}: {len(found)} articles found, not {source.article_count}"
        )
    missing = [a for a in source.articles if a not in articles]
    if missing:
        raise IngestError(f"{source.doc_id}: articles not found: {missing} in {found}")
    rows = [
        r
        for label in source.articles
        for r in article_rows(source, label, articles[label], notes)
    ]
    document = {
        "doc_id": source.doc_id,
        "doc_number": source.doc_number,
        "title": source.title,
        "issuer": source.issuer,
        "issued": source.issued.isoformat(),
        "effective_from": source.effective_from.isoformat(),
        "status_note": source.status_note,
        "amended_by": source.amended_by,
        "replaced": source.replaced,
        "url": source.url,
        "source_sha256": sha256,
        "retrieved_at": retrieved_at,
        "articles_in_document": len(found),
    }
    return document, rows


# ---- download and run -------------------------------------------------------------------


def download(source: Source) -> dict[str, str]:
    request = urllib.request.Request(source.url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read()
    if not data.startswith(b"%PDF"):
        raise IngestError(f"{source.doc_id}: {source.url} did not answer a PDF")
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"{source.doc_id}.pdf").write_bytes(data)
    return {
        "url": source.url,
        "sha256": hashlib.sha256(data).hexdigest(),
        "retrieved_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def pdf_text(path: Path) -> str:
    """The PDF's text by xpdf's `pdftotext` 4.x (`PDFTOTEXT`, else the one on PATH).

    The corpus was read with xpdf 4.00 (Git for Windows ships it). Poppler's `pdftotext`
    lays the consolidated law's footnotes out elsewhere on the page, so the checks would
    fail on it: it is refused up front, by its version line."""
    tool = os.environ.get("PDFTOTEXT") or shutil.which("pdftotext")
    if tool is None:
        raise IngestError("pdftotext is not on PATH; set PDFTOTEXT to xpdf's")
    probe = subprocess.run([tool, "-v"], capture_output=True, check=False)
    version = (probe.stdout + probe.stderr).decode("utf-8", "replace")
    if "pdftotext version 4." not in version or "Glyph & Cog" not in version:
        raise IngestError(
            f"{tool} is not xpdf's pdftotext 4.x ({version.splitlines()[0]!r}); "
            "set PDFTOTEXT to it"
        )
    # xpdf's pdftotext on Windows cannot open a path with non-ASCII letters: read a copy
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "source.pdf"
        shutil.copyfile(path, copy)
        done = subprocess.run(
            [tool, "-enc", "UTF-8", str(copy), "-"], capture_output=True, check=True
        )
    return done.stdout.decode("utf-8")


def _say(line: str) -> None:
    print(line)  # noqa: T201 (CLI output)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--offline", action="store_true", help="reuse data/legal/raw/, no download"
    )
    args = parser.parse_args(argv)
    sources_file = RAW / "sources.json"
    if args.offline:
        fetched = json.loads(sources_file.read_text(encoding="utf-8"))
    else:
        fetched = {s.doc_id: download(s) for s in SOURCES}
        sources_file.write_text(
            json.dumps(fetched, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    documents, rows = [], []
    for source in SOURCES:
        meta = fetched[source.doc_id]
        pdf = RAW / f"{source.doc_id}.pdf"
        if hashlib.sha256(pdf.read_bytes()).hexdigest() != meta["sha256"]:
            raise IngestError(f"{pdf} does not match sources.json")
        document, found = build(
            source, pdf_text(pdf), meta["sha256"], meta["retrieved_at"]
        )
        documents.append(document)
        rows.extend(found)
    refs = [r["ref"] for r in rows]
    if len(refs) != len(set(refs)):
        raise IngestError("a ref is twice")
    CORPUS.write_text(
        json.dumps(
            {"version": CORPUS_VERSION, "documents": documents, "articles": rows},
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    _say(f"{'ref':<24} {'tiêu đề':<64} {'ký tự':>6} {'hiệu lực':>10}")
    for r in rows:
        if r["clause"] is None:
            _say(
                f"{r['ref']:<24} {r['heading'][:64]:<64} {len(r['text']):>6} "
                f"{r['effective_from']:>10}"
            )
    _say(
        f"{len(documents)} văn bản, {sum(r['clause'] is None for r in rows)} điều, "
        f"{len(rows)} dòng (điều, khoản, điểm) -> {CORPUS.relative_to(REPO)}"
    )
    for d in documents:
        _say(
            f"{d['doc_id']}: {d['articles_in_document']} điều trong văn bản, "
            f"sha256 {d['source_sha256']}"
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except IngestError as failed:
        print(f"ingest failed: {failed}", file=sys.stderr)  # noqa: T201 (CLI output)
        sys.exit(1)
