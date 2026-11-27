"""Live web product discovery.

The catalog is a fixed dataset, so some wishes ("red dresses", "sold online right now") are
better served by the open web. This tool turns web search results into the same card shape
the catalog uses, plus a link so the shopper can open the store's own page.

Nothing here is trusted. Titles, snippets and URLs come from third-party pages, so they are
treated as data: URLs must be http(s), text is cleaned and length-bounded, and no model ever
reads a result page. Prices are only what a search snippet states, so they are labelled as
such and the shopper is sent to the store for the current figure.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

#: (query, limit) -> result cards
WebSearch = Callable[[str, int], list[dict[str, Any]]]

# Pages that talk about products without selling them.
_NOT_STORES = (
    "wikipedia.org",
    "youtube.com",
    "reddit.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "twitter.com",
    "x.com",
    "quora.com",
    "medium.com",
    "linkedin.com",
    "tumblr.com",
    "blogspot.com",
    "wordpress.com",
)
# Magazines and guides that write about a product without selling it.
_EDITORIAL_HOSTS = (
    "brides.com", "theknot.com", "vogue.com", "glamour.com", "elle.com", "harpersbazaar.com",
    "cosmopolitan.com", "refinery29.com", "buzzfeed.com", "forbes.com", "nytimes.com",
    "wikihow.com", "pinterest.com", "bridalguide.com", "weddingwire.com", "marieclaire.com",
)  # fmt: skip
_ARTICLE_TITLE = re.compile(
    r"^\s*\d+\s+(?:best|top|ways|ideas|trends)\b|\bbest\b.*\b(?:of|for|in)\s+20\d\d\b"
    r"|\bhow to\b|\bguide\b|\bideas\b|\btrends?\b|\bwhere to buy\b|\breviews? of\b",
    re.IGNORECASE,
)
_RATING = re.compile(
    r"(\d(?:\.\d{1,2})?)\s*(?:/\s*5\b|out of 5\b|stars?\b|★)|\brated\s+(\d(?:\.\d{1,2})?)\b",
    re.IGNORECASE,
)
_RATING_COUNT = re.compile(
    r"([\d,]{1,9})\s*(?:customer\s+)?(?:reviews?|ratings?|votes?)\b", re.IGNORECASE
)
_PRICE = re.compile(r"(?:US\s?)?\$\s?(\d{1,4}(?:,\d{3})*(?:\.\d{1,2})?)")
MAX_TITLE = 160
MAX_SNIPPET = 220


class WebSearchError(Exception):
    """Web search could not be performed; the message is safe to show."""


def _clean(text: Any, limit: int) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def _host(url: str) -> str | None:
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    host = parsed.netloc.lower().split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def _is_store(host: str) -> bool:
    return not any(host == blocked or host.endswith("." + blocked) for blocked in _NOT_STORES)


def parse_rating(*texts: str) -> tuple[float | None, int | None]:
    """A star rating and its review count, when a search snippet states them."""
    rating = count = None
    for text in texts:
        match = _RATING.search(text or "")
        if match and rating is None:
            value = float(match.group(1) or match.group(2))
            if 0 < value <= 5:
                rating = value
        counted = _RATING_COUNT.search(text or "")
        if counted and count is None:
            digits = counted.group(1).replace(",", "")
            if digits.isdigit() and int(digits) > 0:
                count = int(digits)
    return rating, count if rating is not None else None


def is_product_page(title: str, host: str) -> bool:
    """False for magazine, guide and list pages that are not a shop."""
    if any(host == h or host.endswith("." + h) for h in _EDITORIAL_HOSTS):
        return False
    return not _ARTICLE_TITLE.search(title)


def parse_price(*texts: str) -> float | None:
    """The first dollar amount a snippet states, or ``None``."""
    for text in texts:
        match = _PRICE.search(text or "")
        if match:
            value = float(match.group(1).replace(",", ""))
            if 0 < value < 100_000:
                return value
    return None


def normalize(
    text_rows: list[dict[str, Any]], image_rows: list[dict[str, Any]], limit: int
) -> list[dict[str, Any]]:
    """Merge text and image hits into deduplicated, bounded, safe product cards."""
    images: dict[str, str] = {}
    for row in image_rows:
        host = _host(str(row.get("url") or ""))
        picture = str(row.get("thumbnail") or row.get("image") or "")
        if host and picture.startswith("https://") and host not in images:
            images[host] = picture

    cards: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(title: Any, url: Any, snippet: Any, picture: str | None) -> None:
        link = str(url or "").strip()
        host = _host(link)
        key = f"{host}{urlparse(link).path}".rstrip("/").lower() if host else link
        if (
            not host
            or not _is_store(host)
            or key in seen
            or not str(title or "").strip()
            or not is_product_page(str(title), host)
        ):
            return
        seen.add(key)
        rating, rating_count = parse_rating(str(title), str(snippet))
        cards.append(
            {
                "title": _clean(title, MAX_TITLE),
                "url": link,
                "store": host,
                "image_url": picture,
                "price": parse_price(str(title), str(snippet)),
                "rating": rating,
                "rating_number": rating_count,
                "snippet": _clean(snippet, MAX_SNIPPET),
            }
        )

    for row in text_rows:
        host = _host(str(row.get("href") or ""))
        add(row.get("title"), row.get("href"), row.get("body"), images.get(host or ""))
    for row in image_rows:
        add(row.get("title"), row.get("url"), "", str(row.get("thumbnail") or "") or None)
    return cards[:limit]


def make_ddgs_search(*, region: str = "us-en", timeout: int = 10) -> WebSearch:
    """A :data:`WebSearch` backed by the ``ddgs`` metasearch library (no API key)."""

    def search(query: str, limit: int) -> list[dict[str, Any]]:
        try:
            from ddgs import DDGS  # imported lazily so the package is optional
        except ImportError as exc:
            raise WebSearchError("Web search is not installed (run: pip install ddgs).") from exc
        wanted = f"{query} buy online"
        try:
            client = DDGS(timeout=timeout)
            text_rows = client.text(
                wanted, region=region, safesearch="moderate", max_results=limit * 2
            )
            try:
                image_rows = client.images(
                    wanted, region=region, safesearch="moderate", max_results=limit * 2
                )
            except Exception:  # noqa: BLE001 - pictures are a bonus, never a reason to fail
                image_rows = []
        except Exception as exc:  # noqa: BLE001 - any network or provider failure
            raise WebSearchError("Web search could not be reached right now.") from exc
        return normalize(text_rows, image_rows, limit)

    return search
