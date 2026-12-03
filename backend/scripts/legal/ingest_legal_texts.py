"""Build the AML legal tree from the complete articles of the three official PDFs.

    uv run --directory backend python scripts/legal/ingest_legal_texts.py
    uv run --directory backend python scripts/legal/ingest_legal_texts.py --offline

Poppler's pdftotext -layout supplies the words and page breaks. Its pdftohtml XML supplies
bold lines to delimit wrapped headings from body text. Downloads and hashes stay in
data/legal/raw/. The manifest holds one consolidated snapshot, excludes signatures and
appendices, and preserves wording with whitespace normalized. Each provision is dated
from its own and inherited heading footnotes, with mixed text dated at its latest change.
Document identity, dates, article sequence and count, and all footnote markers are required.
"""

import argparse
import hashlib
import itertools
import json
import re
import subprocess
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, NamedTuple

REPO = Path(__file__).resolve().parents[3]
RAW = REPO / "data" / "legal" / "raw"
CORPUS = REPO / "data" / "manifests" / "legal-corpus-v1.json"
USER_AGENT = "agentic-ekyc-legal-ingest/1"

POINTS = "abcdđeghiklmnopqrstuvxy"
NOTE = r"\x00(\d+)\x00"
NOTE_START = r"(?:Khoản|Điều|Điểm|Mục|Chương|Cụm từ|Luật số|Tên)\b"
EFFECTIVE = re.compile(r"có hiệu lực kể từ ngày (\d{1,2}) tháng (\d{1,2}) năm (\d{4})")
HEADING = re.compile(
    r"^(?:(Điều) (\d+[a-z]?)\.|(Chương) ([IVXLCDM]+)|(Mục) (\d+))(?= |\x00|$)"
)
CLAUSE = re.compile(rf"^(\d+[a-z]?)\.(?:{NOTE})? +")
POINT = re.compile(rf"^([{POINTS}])\)(?:{NOTE})? +")
GAZETTE = re.compile(r"^(?:\d+ )?CÔNG BÁO/Số .*")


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
    evidence: tuple[str, ...]  # text the document must contain
    article_count: int  # every article of the document, added ones (33a) included
    footnote_count: int = 0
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
        evidence=(
            "Số: 159 /2026/VBHN-LQ-VPQH",
            "Hà Nội, ngày 28 tháng 9 năm 2026",
            "có hiệu lực kể từ ngày 01 tháng 12 năm 2026",
            "Luật Phòng, chống rửa tiền số 14/2022/QH15 ngày 15 tháng 11 năm 2022",
            "có hiệu lực kể từ ngày 01 tháng 3 năm 2023",
            "Luật số 23/2026/QH16",
            "Luật Phòng, chống rửa tiền số 07/2012/QH13 hết hiệu lực",
        ),
        article_count=68,  # Điều 1-66, 33a and 48a
        footnote_count=26,
        end_marker="VĂN PHÒNG QUỐC HỘI",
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
        evidence=(
            "Số: 27/2025/TT-NHNN",
            "Hà Nội, ngày 15 tháng 9 năm 2025",
            "có hiệu lực thi hành từ ngày 01 tháng 11 năm 2025",
            "Thông tư số 09/2023/TT-NHNN",
        ),
        article_count=13,
        end_marker="./.",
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
    """A source check failed."""


class Line(NamedTuple):
    page: int
    text: str


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def plain(text: str) -> str:
    return normalized(re.sub(NOTE, "", text))


def page_text(path: Path) -> str:
    return subprocess.check_output(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"], text=True
    )


def bold_lines(path: Path) -> tuple[frozenset[str], ...]:
    xml = subprocess.check_output(
        ["pdftohtml", "-q", "-xml", "-i", "-hidden", "-nomerge", "-stdout", str(path)]
    )
    pages = []
    for page in ET.fromstring(xml).findall("page"):
        # A line can contain several adjacent font runs, including split Vietnamese glyphs.
        bold = [run for run in page.findall("text") if run.find("b") is not None]
        y = lambda run: int(run.attrib["top"])  # noqa: E731
        lines = [
            normalized("".join("".join(run.itertext()) for run in group))
            for _, group in itertools.groupby(sorted(bold, key=y), key=y)
        ]
        pages.append(frozenset(line for line in lines if line))
    return tuple(pages)


def clean(text: str, footnote_count: int) -> tuple[list[Line], dict[int, str]]:
    lines: list[Line] = []
    notes: dict[int, str] = {}
    for page, raw in enumerate(text.split("\f"), 1):
        page_lines = [normalized(line) for line in raw.splitlines()]
        body = [
            line
            for line in page_lines
            if line
            and not GAZETTE.match(line)
            and not line.startswith(
                ("Người ký:", "Email:", "Cơ quan:", "Thời gian ký:")
            )
        ]
        if body and body[0].isdigit():
            body.pop(0)
        if footnote_count:
            first = len(notes) + 1
            for i, line in enumerate(body):
                if re.match(rf"^{first} {NOTE_START}", line) or (
                    line == str(first)
                    and i + 1 < len(body)
                    and re.match(NOTE_START, body[i + 1])
                ):
                    note_text = " ".join(body[i:])
                    for number in range(first, footnote_count + 1):
                        prefix = f"{number} "
                        if not note_text.startswith(prefix):
                            break
                        following = re.search(
                            rf"\s{number + 1} (?={NOTE_START})", note_text
                        )
                        end = following.start() if following else len(note_text)
                        notes[number] = note_text[len(prefix) : end]
                        note_text = note_text[end:].lstrip()
                    body = body[:i]
                    break
        lines.extend(Line(page, line) for line in body)
    if len(notes) != footnote_count:
        raise IngestError(f"{len(notes)} footnotes found, expected {footnote_count}")

    # Superscripts are attached to the preceding word, punctuation or provision label.
    at = 0
    for number in notes:
        marker = re.compile(rf"(?:\b[^\W\d_]+|[.)])({number})(?=[\s.,;:]|$)")
        for i in range(at, len(lines)):
            line = lines[i]
            if found := marker.search(line.text):
                a, b = found.span(1)
                # A word like QH15 is part of a document number, not a superscript.
                if a >= 2 and line.text[a - 2 : a] == "QH":
                    continue
                lines[i] = Line(
                    line.page, f"{line.text[:a]}\x00{number}\x00{line.text[b:]}"
                )
                at = i
                break
        else:
            raise IngestError(f"marker of footnote {number} not found")
    return lines, notes


def _effective(text: str, notes: dict[int, str], base: date) -> date:
    dates = [base]
    for number in re.findall(NOTE, text):
        if match := EFFECTIVE.search(notes[int(number)]):
            dates.append(date(int(match[3]), int(match[2]), int(match[1])))
    return max(dates)


def _body(lines: list[Line]) -> str:
    return plain(" ".join(line.text for line in lines))


def _next_article(previous: str, label: str) -> bool:
    prev = int(previous.rstrip("abcdefghijklmnopqrstuvwxyz"))
    letter = previous[-1] if previous[-1].isalpha() else "`"
    return label in {str(prev + 1), f"{prev}{chr(ord(letter) + 1)}"}


def _parts(
    lines: list[Line], pattern: re.Pattern[str]
) -> list[tuple[re.Match[str], list[Line]]]:
    """Split direct provision labels in reading order, keeping quoted amendments intact."""
    parts: list[tuple[re.Match[str], list[Line]]] = []
    quoted = False
    active = False
    for line in lines:
        found = pattern.match(line.text) if not quoted else None
        if found:
            label = found[1]
            if pattern is CLAUSE:
                direct = (
                    label == "1" if not parts else _next_article(parts[-1][0][1], label)
                )
            else:
                direct = len(parts) < len(POINTS) and label == POINTS[len(parts)]
            if not direct:
                raise IngestError(
                    f"unexpected provision label {label!r} on page {line.page}"
                )
            parts.append((found, [Line(line.page, line.text[found.end() :])]))
            active = True
        elif active:
            parts[-1][1].append(line)
        # A quotation opened at the start of a paragraph contains the text of another law.
        if line.text.startswith("“"):
            quoted = True
        if "”" in line.text:
            quoted = False
    return parts


def build(
    source: Source,
    text: str,
    bold: tuple[frozenset[str], ...],
    sha256: str,
    retrieved_at: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    flat = normalized(text)
    for needed in source.evidence:
        if needed not in flat:
            raise IngestError(f"{source.doc_id}: {needed!r} is not in the text")
    if source.end_marker:
        # Keep terminal punctuation, but omit certification, signatures, and appendices.
        if source.end_marker == "./.":
            stop = re.search(r"\./\.[ \t]*\n", text)
            end = stop.end() if stop else 0
        else:
            stop = re.search(rf"(?m)^ *{re.escape(source.end_marker)} *$", text)
            end = stop.start() if stop else 0
        if not end:
            raise IngestError(f"{source.doc_id}: end marker not found")
        text = text[:end]
    lines, notes = clean(text, source.footnote_count)
    nodes: list[dict[str, Any]] = []

    def add(
        ref: str,
        kind: str,
        label: str,
        heading: str,
        body: str,
        page: int,
        when: date,
        parent: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        node = {
            "ref": ref,
            "doc_id": source.doc_id,
            "parent": parent["ref"] if parent else None,
            "kind": kind,
            "label": label,
            "path": f"{parent['path']} › {label}" if parent else label,
            "heading": heading,
            "text": body,
            "source_page": page,
            "source_url": f"{source.url}#page={page}",
            "effective_from": when.isoformat(),
            "effective_to": None,
        }
        nodes.append(node)
        return node

    headings = [
        (i, match)
        for i, line in enumerate(lines)
        if (match := HEADING.match(line.text))
    ]
    preamble = _body(lines[: headings[0][0]]) if headings else ""
    title = re.search(re.escape(source.title), preamble, re.IGNORECASE)
    if not title:
        raise IngestError(f"{source.doc_id}: document title not found")
    root = add(
        source.doc_id,
        "document",
        source.title,
        title[0],
        preamble[title.end() :].strip(),
        1,
        source.effective_from,
    )
    chapter = section = None
    previous = "0"
    articles = 0
    for i, (start, match) in enumerate(headings):
        stop = headings[i + 1][0] if i + 1 < len(headings) else len(lines)
        line = lines[start]
        if line.page > len(bold):
            raise IngestError(
                f"{source.doc_id}: missing typography for page {line.page}"
            )
        # On the first line the number and title may have a superscript note between them.
        candidate = plain(line.text)
        if (
            candidate.removesuffix(" (được bãi bỏ)") not in bold[line.page - 1]
            and candidate not in bold[line.page - 1]
        ):
            raise IngestError(
                f"{source.doc_id}: heading not found in PDF typography: {candidate!r}"
            )
        at = start + 1
        while (
            at < stop
            and lines[at].page == line.page
            and plain(lines[at].text) in bold[line.page - 1]
        ):
            at += 1
        raw_heading = (
            line.text[match.end() :]
            + " "
            + " ".join(x.text for x in lines[start + 1 : at])
        )
        heading = plain(raw_heading)
        if not heading:
            raise IngestError(f"{source.doc_id}: missing heading for {candidate!r}")
        when = _effective(
            " ".join(x.text for x in lines[start:at]), notes, source.effective_from
        )
        if number := match[4]:
            chapter = add(
                f"{source.doc_id}/C{number}",
                "chapter",
                f"Chương {number}",
                heading,
                heading,
                line.page,
                when,
                root,
            )
            section = None
        elif number := match[6]:
            if chapter is None:
                raise IngestError(
                    f"{source.doc_id}: section without chapter on page {line.page}"
                )
            section = add(
                f"{chapter['ref']}/M{number}",
                "section",
                f"Mục {number}",
                heading,
                heading,
                line.page,
                when,
                chapter,
            )
        else:
            number = match[2]
            if not _next_article(previous, number):
                raise IngestError(
                    f"{source.doc_id}: article order {previous} → {number}"
                )
            previous = number
            articles += 1
            body = lines[at:stop]
            ref = f"{source.doc_id}/D{number}"
            article = add(
                ref,
                "article",
                f"Điều {number}",
                heading,
                _body(body) or heading,
                line.page,
                _effective(" ".join(x.text for x in body), notes, when),
                section or chapter or root,
            )
            for label, clause_lines in _parts(body, CLAUSE):
                clause_date = _effective(label[0], notes, when)
                clause = add(
                    f"{ref}/K{label[1]}",
                    "clause",
                    f"Khoản {label[1]}",
                    f"Khoản {label[1]}",
                    _body(clause_lines),
                    clause_lines[0].page,
                    _effective(
                        " ".join(x.text for x in clause_lines), notes, clause_date
                    ),
                    article,
                )
                for letter, point_lines in _parts(clause_lines, POINT):
                    point_ref = "dd" if letter[1] == "đ" else letter[1]
                    point_date = _effective(
                        letter[0] + " ".join(x.text for x in point_lines),
                        notes,
                        clause_date,
                    )
                    add(
                        f"{clause['ref']}/P{point_ref}",
                        "point",
                        f"Điểm {letter[1]}",
                        f"Điểm {letter[1]}",
                        _body(point_lines),
                        point_lines[0].page,
                        point_date,
                        clause,
                    )
    if articles != source.article_count:
        raise IngestError(
            f"{source.doc_id}: {articles} articles found, expected {source.article_count}"
        )
    if len(nodes) != len({node["ref"] for node in nodes}):
        raise IngestError(f"{source.doc_id}: duplicate ref")
    if source.doc_id == "TT27_2025":
        # Article 13(3) sets a separate commencement date for Article 10(1)(b).
        index = {node["ref"]: node for node in nodes}
        commencement = index["TT27_2025/D13/K3"]["text"]
        if commencement != (
            "Quy định tại điểm b khoản 1 Điều 10 Thông tư này có hiệu lực thi hành từ "
            "ngày 01 tháng 01 năm 2026."
        ):
            raise IngestError("TT27_2025: expected Article 10 commencement provision")
        for ref in ("TT27_2025/D10", "TT27_2025/D10/K1", "TT27_2025/D10/K1/Pb"):
            index[ref]["effective_from"] = "2026-01-01"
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
        "version_label": source.version_label,
        "source_sha256": sha256,
        "retrieved_at": retrieved_at,
        "articles_in_document": articles,
    }
    return document, nodes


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="reuse data/legal/raw/")
    args = parser.parse_args()
    sources_file = RAW / "sources.json"
    if args.offline:
        fetched = json.loads(sources_file.read_text(encoding="utf-8"))
    else:
        fetched = {source.doc_id: download(source) for source in SOURCES}
        sources_file.write_text(json.dumps(fetched, indent=2) + "\n", encoding="utf-8")
    documents, nodes = [], []
    for source in SOURCES:
        meta = fetched[source.doc_id]
        pdf = RAW / f"{source.doc_id}.pdf"
        if hashlib.sha256(pdf.read_bytes()).hexdigest() != meta["sha256"]:
            raise IngestError(f"{pdf} does not match sources.json")
        document, found = build(
            source,
            page_text(pdf),
            bold_lines(pdf),
            meta["sha256"],
            meta["retrieved_at"],
        )
        documents.append(document)
        nodes.extend(found)
        print(
            f"{source.doc_id}: {document['articles_in_document']} articles, {len(found)} nodes, sha256 {meta['sha256']}"
        )  # noqa: T201
    CORPUS.write_text(
        json.dumps(
            {"version": 1, "documents": documents, "nodes": nodes},
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    try:
        main()
    except IngestError as failed:
        print(f"ingest failed: {failed}", file=sys.stderr)  # noqa: T201
        sys.exit(1)
