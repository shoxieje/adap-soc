"""Read-only internet lookup tool for general banking & AML questions not in local data.

Lives in `app.chatbot` (outside `ekyc.agent`) so the LLM layer keeps S-13 separation.
Uses public, zero-key endpoints (DuckDuckGo HTML Lite + Wikipedia REST Search API) with
a short timeout, strict `https://` URL filtering, and local PII blocking before any
outbound request is made.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from html import unescape
from typing import Any, Final
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

from app.chatbot._common import elapsed_ms
from app.core.config import settings
from ekyc.agent.copilot.evidence import contains_pii
from ekyc.contracts.chatbot import (
    ToolMeta,
    ToolResponse,
    WebSearchData,
    WebSearchHit,
    WebSearchParams,
)

log = logging.getLogger(__name__)

_USER_AGENT: Final = "Agentic-eKYC-Copilot/1.0 (+https://localhost)"
_TIMEOUT_SECONDS: Final = 6.0
_SNIPPET_MAX: Final = 320

_HTML_TAG = re.compile(r"<[^>]+>")
_DDG_LINK = re.compile(
    r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_DDG_SNIPPET = re.compile(
    r'class="result__snippet"[^>]*>(.*?)</(?:a|div|span)>',
    re.IGNORECASE | re.DOTALL,
)


def _clean_text(raw: str, *, max_len: int = _SNIPPET_MAX) -> str:
    text = unescape(_HTML_TAG.sub(" ", raw))
    text = " ".join(text.split())
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def _normalize_url(raw: str) -> str | None:
    url = unescape(raw).strip()
    if url.startswith("//"):
        url = "https:" + url
    parsed = urlsplit(url)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        target = qs.get("uddg", [None])[0]
        if target:
            url = unquote(target).strip()
            parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return None
    return url


def _domain(url: str) -> str:
    return urlsplit(url).netloc.removeprefix("www.")


def _search_duckduckgo(
    client: httpx.Client, query: str, limit: int
) -> list[WebSearchHit]:
    resp = client.get(
        "https://html.duckduckgo.com/html/",
        params={"q": query, "kl": "vn-vi"},
    )
    resp.raise_for_status()
    body = resp.text
    links = _DDG_LINK.findall(body)
    snippets = _DDG_SNIPPET.findall(body)
    hits: list[WebSearchHit] = []
    seen_urls: set[str] = set()
    for idx, (raw_href, raw_title) in enumerate(links):
        url = _normalize_url(raw_href)
        if not url or url in seen_urls:
            continue
        title = _clean_text(raw_title, max_len=160)
        snippet = _clean_text(snippets[idx]) if idx < len(snippets) else title
        if not title or not snippet or contains_pii(title) or contains_pii(snippet):
            continue
        seen_urls.add(url)
        hits.append(
            WebSearchHit(
                title=title,
                snippet=snippet,
                url=url,
                source_domain=_domain(url),
            )
        )
        if len(hits) >= limit:
            break
    return hits


def _search_wikipedia(
    client: httpx.Client, query: str, limit: int, *, lang: str = "vi"
) -> list[WebSearchHit]:
    resp = client.get(
        f"https://{lang}.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": limit,
            "format": "json",
            "utf8": 1,
        },
    )
    resp.raise_for_status()
    payload = resp.json()
    items = payload.get("query", {}).get("search", [])
    hits: list[WebSearchHit] = []
    for item in items:
        title = _clean_text(str(item.get("title", "")), max_len=160)
        snippet = _clean_text(str(item.get("snippet", "")))
        page_id = item.get("pageid")
        if not title or not snippet or not page_id:
            continue
        if contains_pii(title) or contains_pii(snippet):
            continue
        url = f"https://{lang}.wikipedia.org/?curid={page_id}"
        hits.append(
            WebSearchHit(
                title=title,
                snippet=snippet,
                url=url,
                source_domain=f"{lang}.wikipedia.org",
            )
        )
        if len(hits) >= limit:
            break
    return hits


def _default_fetch(query: str, limit: int) -> tuple[list[WebSearchHit], str]:
    if not settings.CHATBOT_WEB_SEARCH:
        return [], "web:disabled"
    sources_used: list[str] = []
    hits: list[WebSearchHit] = []
    seen_urls: set[str] = set()

    with httpx.Client(
        timeout=_TIMEOUT_SECONDS,
        follow_redirects=True,
        headers={"User-Agent": _USER_AGENT},
    ) as client:
        providers: tuple[tuple[str, Callable[[], list[WebSearchHit]]], ...] = (
            ("duckduckgo", lambda: _search_duckduckgo(client, query, limit)),
            (
                "vi.wikipedia",
                lambda: _search_wikipedia(client, query, limit, lang="vi"),
            ),
            (
                "en.wikipedia",
                lambda: _search_wikipedia(client, query, limit, lang="en"),
            ),
        )
        for provider_name, fn in providers:
            if len(hits) >= limit:
                break
            try:
                batch = fn()
            except Exception as exc:
                log.warning(
                    "search_banking_web provider %s failed: %s", provider_name, exc
                )
                continue
            added = False
            for hit in batch:
                if hit.url in seen_urls:
                    continue
                seen_urls.add(hit.url)
                hits.append(hit)
                added = True
                if len(hits) >= limit:
                    break
            if added:
                sources_used.append(provider_name)

    source = "web:" + ("+".join(sources_used) if sources_used else "unavailable")
    return hits, source


_fetch_web: Callable[[str, int], tuple[list[WebSearchHit], str]] = _default_fetch


def search_banking_web(query: str, limit: int = 3) -> dict[str, Any]:
    """Search public web sources for general banking/AML information not stored locally."""
    started = time.perf_counter()
    params = WebSearchParams(query=query.strip(), limit=limit)

    if contains_pii(params.query):
        return (
            ToolResponse(
                status="error",
                data={
                    "error": "PII_BLOCKED",
                    "message": "Không gửi thông tin định danh nhạy cảm ra công cụ tra cứu Internet.",
                },
                meta=ToolMeta(source="web:blocked"),
            )
            .with_latency(elapsed_ms(started))
            .as_dict()
        )

    hits, source = _fetch_web(params.query, params.limit)
    if not hits:
        return (
            ToolResponse(
                status="empty",
                data={
                    "query": params.query,
                    "message": "Không tìm thấy kết quả phù hợp từ nguồn tra cứu Internet.",
                },
                meta=ToolMeta(source=source),
            )
            .with_latency(elapsed_ms(started))
            .as_dict()
        )

    data = WebSearchData(
        query=params.query,
        total_results=len(hits),
        results=hits[: params.limit],
    )
    return (
        ToolResponse(
            status="ok",
            data=data.model_dump(mode="json"),
            meta=ToolMeta(source=source),
        )
        .with_latency(elapsed_ms(started))
        .as_dict()
    )
