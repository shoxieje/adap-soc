"""Download the #4 forgery / recapture sets into data/raw/forgery/ (data.md, D-036: public, no
application needed).

    uv run --directory backend python ../data/download/forgery.py [--only dlc,sidtd,...] [--list]

What it fetches, and why only part of it:
- DLC-2021 (CC BY-SA 2.5, Zenodo): genuine laminated mock IDs (`or`), grey and colour paper
  copies (`cg`, `cc`) and screen recaptures (`re`). The archives are mostly video; only the
  annotated frames are read, `FRAMES_PER_CLIP` per clip spread evenly over its 5 s, with the
  clip's corner annotation. The 50 annotated frames of a clip are near-duplicates.
- SIDTD (CC BY 4.0, CVC): forged and genuine mock IDs. `clips_cropped`: `SIDTD_PER_CLASS`
  forged and genuine dewarped frames, spread round-robin over the documents; `templates`: all.
- FantasyID (CC BY 4.0 / CC0, Zenodo): genuine and digitally manipulated fantasy ID cards; all.
- IDNet part 1, Estonia (CC0, Zenodo): synthetic documents with four fraud types; all.

Zip archives are read by HTTP range requests, so only the chosen entries are downloaded; the
split DLC archives (`re.z01` ... `re.zip`) are read as one file. Whole files are downloaded in
parallel chunks and checked against the server's MD5. Zenodo throttles each connection, not
the total, so it gets 16; the CVC server tops out near 2 MB/s and gets 4. Sampling is seeded and
deterministic; a file already on disk is skipped, so a rerun resumes. Never commit the files.
"""

import argparse
import hashlib
import http.client
import io
import json
import random
import re
import struct
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

DEST = Path(__file__).resolve().parents[1] / "raw" / "forgery"
SEED = 20261121
FRAMES_PER_CLIP = 5
SIDTD_PER_CLASS = 2000
ZENODO = "https://zenodo.org/records/{record}/files/{name}?download=1"
CVC = "http://datasets.cvc.uab.es/SIDTD/{name}"
WORKERS = {"zenodo.org": 16, "datasets.cvc.uab.es": 4}  # whole-file chunks
ENTRY_WORKERS = 4  # grouped entry reads
SPAN_GAP = 1 << 20  # entries closer than this share a request
SPAN_MAX = 32 << 20
USER_AGENT = "dataset-fetch/1.0"

# ---- HTTP ----------------------------------------------------------------------------------


def _request(url: str, start: int | None = None, end: int | None = None) -> bytes:
    """GET (a byte range of) `url`. Errors retry with backoff; a 429 (rate limit) waits what
    the server asks (Retry-After, else 30 s) and does not use up the retries."""
    headers = {"User-Agent": USER_AGENT}
    if start is not None:
        headers["Range"] = f"bytes={start}-{end}"
    attempt, waited = 0, 0
    while True:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            if start is not None and end is not None and len(data) != end - start + 1:
                raise OSError(f"short read {len(data)} of {end - start + 1}")
            return data
        except urllib.error.HTTPError as e:
            if e.code == 429 and waited < 3600:
                pause = int(e.headers.get("Retry-After") or 30)
                waited += pause
                time.sleep(pause)
                continue
            attempt += 1
            if attempt == 6:
                raise
            time.sleep(2**attempt)
        except (urllib.error.URLError, http.client.HTTPException, OSError, TimeoutError) as e:
            attempt += 1
            if attempt == 6:
                raise
            time.sleep(2**attempt)
            print(f"  retry {attempt} {url[-60:]}: {e}", file=sys.stderr)


def _size(url: str) -> int:
    for _ in range(120):
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as r:
                return int(r.headers["Content-Length"])
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 30))
    raise OSError(f"{url}: still rate-limited after an hour")


def _workers(url: str) -> int:
    return next((n for host, n in WORKERS.items() if host in url), 4)


# ---- A zip read by range requests, single or split ------------------------------------------


@dataclass(frozen=True)
class Entry:
    name: str
    method: int  # 0 stored, 8 deflate
    csize: int
    size: int
    offset: int  # of the local header, from the start of the concatenated parts


class RemoteZip:
    """The parts of one archive in order (`x.z01`, ..., `x.zip`, or just `x.zip`), read as one
    file. Offsets inside a split zip are relative to the part they start in."""

    def __init__(self, urls: list[str]) -> None:
        self.urls = urls
        self.sizes = [_size(u) for u in urls]
        self.starts = [sum(self.sizes[:i]) for i in range(len(urls))]
        self.total = sum(self.sizes)

    def read(self, start: int, length: int) -> bytes:
        out, pos, end = [], start, start + length
        for url, base, size in zip(self.urls, self.starts, self.sizes, strict=True):
            if pos >= end:
                break
            if base <= pos < base + size:
                stop = min(end, base + size)
                out.append(_request(url, pos - base, stop - base - 1))
                pos = stop
        return b"".join(out)

    def entries(self) -> list[Entry]:
        tail_len = min(self.total, 1 << 20)
        tail = self.read(self.total - tail_len, tail_len)
        eocd = tail.rfind(b"PK\x05\x06")
        if eocd < 0:
            raise ValueError("no end-of-central-directory record")
        _, _, cd_disk, _, n, cd_size, cd_off, _ = struct.unpack(
            "<IHHHHIIH", tail[eocd : eocd + 22]
        )
        loc = tail.rfind(b"PK\x06\x07", 0, eocd)  # zip64 locator
        if loc >= 0:
            _, z64_disk, z64_off, _ = struct.unpack("<IIQI", tail[loc : loc + 20])
            rec = self.read(self.starts[z64_disk] + z64_off, 56)
            n, cd_size, cd_off = struct.unpack("<QQQ", rec[32:56])
            cd_disk = struct.unpack("<I", rec[20:24])[0]
        cd = self.read(self.starts[cd_disk] + cd_off, cd_size)
        out, p = [], 0
        for _ in range(n):
            (sig, _, _, _, method, _, _, _, csize, size, nlen, xlen, clen, disk, _, _,
             off) = struct.unpack("<IHHHHHHIIIHHHHHII", cd[p : p + 46])  # fmt: skip
            if sig != 0x02014B50:
                raise ValueError("bad central directory")
            name = cd[p + 46 : p + 46 + nlen].decode("utf-8", "replace")
            extra = cd[p + 46 + nlen : p + 46 + nlen + xlen]
            q = 0
            while q + 4 <= len(extra):  # zip64 extra: only the fields that overflowed
                tag, ln = struct.unpack("<HH", extra[q : q + 4])
                if tag == 1:
                    vals, r = extra[q + 4 : q + 4 + ln], 0
                    if size == 0xFFFFFFFF:
                        size, r = struct.unpack("<Q", vals[r : r + 8])[0], r + 8
                    if csize == 0xFFFFFFFF:
                        csize, r = struct.unpack("<Q", vals[r : r + 8])[0], r + 8
                    if off == 0xFFFFFFFF:
                        off, r = struct.unpack("<Q", vals[r : r + 8])[0], r + 8
                    if disk == 0xFFFF:
                        disk = struct.unpack("<I", vals[r : r + 4])[0]
                q += 4 + ln
            out.append(Entry(name, method, csize, size, self.starts[disk] + off))
            p += 46 + nlen + xlen + clen
        return out

    def extract(self, e: Entry, head: bytes | None = None) -> bytes:
        """One entry; `head` is bytes already read from its local header on, if any."""
        if head is None:
            head = self.read(e.offset, 30 + 512 + e.csize)
        nlen, xlen = struct.unpack("<HH", head[26:30])
        start = 30 + nlen + xlen
        data = head[start : start + e.csize]
        if len(data) < e.csize:
            data += self.read(e.offset + len(head), e.csize - len(data))
        if e.method == 8:
            data = zlib.decompress(data, -15)
        elif e.method != 0:
            raise ValueError(f"{e.name}: compression method {e.method}")
        if len(data) != e.size:
            raise ValueError(f"{e.name}: {len(data)} bytes, expected {e.size}")
        return data


def _fetch_entries(z: RemoteZip, chosen: list[Entry], root: Path, strip: int = 0) -> None:
    """Write the chosen entries under `root`, keeping their paths (minus `strip` leading parts)."""
    todo = []
    for e in chosen:
        target = root.joinpath(*e.name.split("/")[strip:])
        if not (target.is_file() and target.stat().st_size == e.size):
            todo.append((e, target))
    print(f"  {len(chosen)} entries, {len(todo)} to fetch "
          f"({sum(e.csize for e, _ in todo) / 1e9:.2f} GB)")  # fmt: skip
    # Neighbouring entries come down in one request: Zenodo allows 133 requests a minute.
    todo.sort(key=lambda it: it[0].offset)
    spans: list[list[tuple[Entry, Path]]] = []
    for it in todo:
        last = spans[-1][-1][0] if spans else None
        start = spans[-1][0][0].offset if spans else 0
        end = it[0].offset + it[0].csize + 600
        if last and it[0].offset - (last.offset + last.csize) < SPAN_GAP and end - start < SPAN_MAX:
            spans[-1].append(it)
        else:
            spans.append([it])
    print(f"  in {len(spans)} requests", flush=True)
    done, lock, t0 = [0], threading.Lock(), time.time()

    def one(span: list[tuple[Entry, Path]]) -> None:
        start = span[0][0].offset
        end = min(z.total, span[-1][0].offset + span[-1][0].csize + 600)
        blob = z.read(start, end - start)
        for e, target in span:
            data = z.extract(e, blob[e.offset - start :])
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(target)
        with lock:
            done[0] += 1
            if done[0] % 100 == 0 or done[0] == len(spans):
                print(f"  {done[0]}/{len(spans)} requests  {time.time() - t0:.0f}s", flush=True)

    with ThreadPoolExecutor(min(_workers(z.urls[0]), ENTRY_WORKERS)) as pool:
        list(pool.map(one, spans))


# ---- Whole files in parallel chunks ------------------------------------------------------------


def _fetch_file(url: str, target: Path, md5: str | None) -> None:
    if target.is_file() and (md5 is None or _md5(target) == md5):
        print(f"  have {target.name}")
        return
    size = _size(url)
    chunk = 32 << 20
    ranges = [(s, min(s + chunk, size) - 1) for s in range(0, size, chunk)]
    print(f"  {target.name}: {size / 1e9:.2f} GB in {len(ranges)} chunks", flush=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    log = target.with_suffix(target.suffix + ".chunks")  # chunk starts already written: resume
    done_starts = set(map(int, log.read_text().split())) if tmp.is_file() and log.is_file() else set()
    if not done_starts:
        with tmp.open("wb") as f:
            f.truncate(size)
    todo = [r for r in ranges if r[0] not in done_starts]
    print(f"  {len(ranges) - len(todo)} chunks already here", flush=True)
    lock, done, t0 = threading.Lock(), [0], time.time()

    def one(r: tuple[int, int]) -> None:
        data = _request(url, *r)
        with lock:
            with tmp.open("r+b") as f:
                f.seek(r[0])
                f.write(data)
            with log.open("a") as f:
                f.write(f"{r[0]}\n")
            done[0] += 1
            if done[0] % 10 == 0 or done[0] == len(todo):
                mb = done[0] * chunk / 1e6
                print(f"  {done[0]}/{len(todo)}  {mb / (time.time() - t0):.1f} MB/s",
                      flush=True)  # fmt: skip

    with ThreadPoolExecutor(_workers(url)) as pool:
        list(pool.map(one, todo))
    if md5 is not None and _md5(tmp) != md5:
        log.unlink(missing_ok=True)
        raise ValueError(f"{target.name}: MD5 mismatch")
    tmp.replace(target)
    log.unlink(missing_ok=True)


def _md5(path: Path) -> str:
    h = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---- Sampling ----------------------------------------------------------------------------------


def _window(items: list[str], k: int, step: int = 2) -> list[str]:
    """k items, every `step`-th, from the middle of the sorted list: different views of the
    clip that sit close together in the archive, so they come down in one request."""
    items = sorted(items)
    span = (k - 1) * step + 1
    if len(items) <= span:
        return items[::step][:k]
    start = (len(items) - span) // 2
    return items[start : start + span : step]


def _round_robin(groups: dict[str, list[Entry]], k: int, rng: random.Random) -> list[Entry]:
    """k entries taken one per group in turn, so every document is represented."""
    pools = {g: rng.sample(v, len(v)) for g, v in sorted(groups.items())}
    out: list[Entry] = []
    while len(out) < k and any(pools.values()):
        for g in sorted(pools):
            if pools[g] and len(out) < k:
                out.append(pools[g].pop())
    return out


# ---- Sources -----------------------------------------------------------------------------------

DLC_PARTS = {  # video type: (Zenodo record, archive parts in order)
    "or": (7467028, ["or.zip"]),
    "cg": (7467028, ["cg.zip"]),
    "cc": (6466764, [f"cc.z0{i}" for i in range(1, 8)] + ["cc.zip"]),
    "re": (7467004, [f"re.z0{i}" for i in range(1, 9)] + ["re.zip"]),
}
DLC_FRAME = re.compile(r"^(\w\w)/clips/images/(\w+)/([^/]+)/[^/]+\.jpg$")
DLC_ANNOT = re.compile(r"^(\w\w)/clips/annotations/(\w+)/([^/]+)\.json$")


def dlc(listing: bool) -> None:
    for kind, (record, parts) in DLC_PARTS.items():
        print(f"DLC-2021 {kind}")
        z = RemoteZip([ZENODO.format(record=record, name=p) for p in parts])
        entries = z.entries()
        if listing:
            _summary(entries)
            continue
        clips: dict[str, list[Entry]] = defaultdict(list)
        annots = []
        for e in entries:
            if m := DLC_FRAME.match(e.name):
                clips[f"{m[2]}/{m[3]}"].append(e)
            elif DLC_ANNOT.match(e.name):
                annots.append(e)
        by_name = {e.name: e for es in clips.values() for e in es}
        chosen = [
            by_name[n]
            for es in clips.values()
            for n in _window([e.name for e in es], FRAMES_PER_CLIP)
        ]
        print(f"  {len(clips)} clips")
        _fetch_entries(z, chosen + annots, DEST / "dlc")


SIDTD_FILE = re.compile(r"^clips_cropped/(Images|annotations)/(reals|fakes)/(.+)$")
SIDTD_DOC = re.compile(r"^([a-z]+_[a-z]+)_(\d+)_")  # e.g. esp_id_23_..., the MIDV document


def sidtd(listing: bool) -> None:
    print("SIDTD clips_cropped")
    z = RemoteZip([CVC.format(name="clips_cropped.zip")])
    entries = z.entries()
    if listing:
        _summary(entries)
    else:
        rng = random.Random(SEED)
        images: dict[str, dict[str, list[Entry]]] = {"reals": defaultdict(list),
                                                     "fakes": defaultdict(list)}  # fmt: skip
        annots = []
        for e in entries:
            m = SIDTD_FILE.match(e.name)
            if not m or e.name.endswith("/"):
                continue
            if m[1] == "annotations":
                annots.append(e)
            elif d := SIDTD_DOC.match(m[3]):
                images[m[2]][f"{d[1]}_{d[2]}"].append(e)
        chosen = annots[:]
        for label, groups in images.items():
            picked = _round_robin(groups, SIDTD_PER_CLASS, rng)
            print(f"  {label}: {len(picked)} of {sum(map(len, groups.values()))} "
                  f"from {len(groups)} documents")  # fmt: skip
            chosen += picked
        _fetch_entries(z, chosen, DEST / "sidtd")
    print("SIDTD templates")
    _fetch_file(CVC.format(name="templates.zip"), DEST / "sidtd" / "templates.zip", None)
    if not listing:
        _unzip(DEST / "sidtd" / "templates.zip", DEST / "sidtd")


def fantasyid(listing: bool) -> None:
    print("FantasyID")
    target = DEST / "fantasyid" / "FantasyID.tgz"
    if listing:
        print(f"  {_size(ZENODO.format(record=17063366, name='FantasyID.tgz')) / 1e9:.2f} GB tgz")
        return
    _fetch_file(ZENODO.format(record=17063366, name="FantasyID.tgz"), target,
                "5a6e608762f640db026ac122b4400a72")  # fmt: skip
    if not (target.parent / ".extracted").exists():
        with tarfile.open(target) as t:
            t.extractall(target.parent, filter="data")
        (target.parent / ".extracted").touch()


def idnet(listing: bool) -> None:
    print("IDNet part 1, EST")
    url = ZENODO.format(record=13854897, name="EST.zip")
    if listing:
        _summary(RemoteZip([url]).entries())
        return
    target = DEST / "idnet" / "EST.zip"
    _fetch_file(url, target, "3f2c587de100e502ee294ee8df23934b")
    _unzip(target, target.parent)


def _unzip(archive: Path, dest: Path) -> None:
    marker = dest / f".{archive.stem}.extracted"
    if marker.exists():
        return
    with zipfile.ZipFile(archive) as z:
        z.extractall(dest)
    marker.touch()


def _summary(entries: Iterable[Entry]) -> None:
    groups: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for e in entries:
        key = re.sub(r"\d+", "#", "/".join(e.name.split("/")[:4]))
        groups[key][0] += 1
        groups[key][1] += e.csize
    for k, (n, b) in sorted(groups.items(), key=lambda kv: -kv[1][1])[:15]:
        print(f"  {n:7d} {b / 1e9:6.2f} GB  {k}")


SOURCES: dict[str, Callable[[bool], None]] = {
    "fantasyid": fantasyid,
    "idnet": idnet,
    "sidtd": sidtd,
    "dlc": dlc,
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=",".join(SOURCES))
    ap.add_argument("--list", action="store_true", help="show what is inside, fetch nothing")
    args = ap.parse_args()
    names = args.only.split(",")
    if unknown := set(names) - set(SOURCES):
        print(f"unknown source(s): {', '.join(sorted(unknown))}", file=sys.stderr)
        return 2
    print(f"into {DEST}")
    for name in names:
        SOURCES[name](args.list)
    if not args.list:
        (DEST / f"fetch-{'-'.join(names)}.json").write_text(
            json.dumps({"seed": SEED, "frames_per_clip": FRAMES_PER_CLIP,
                        "sidtd_per_class": SIDTD_PER_CLASS, "sources": names}, indent=2)
        )  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
