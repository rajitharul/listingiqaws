"""
Step 2: run every shopper search on Google, through Serper.

Ported from `backend/providers/discovery/serper.py`. Each search runs on two
channels, because they fail in opposite directions:

  * `/shopping` gives merchant, price, rating and review count, but every link
    is a google.com interstitial — there is no product page to read. Those
    results are kept as metadata, with no URL.
  * `/search` gives real product URLs on any site (marketplaces, brand stores)
    and no commercial data at all.

`pool.py` joins the two by title.
"""
from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import dataclass, field

import httpx

import platforms
from config import (
    SERPER_API_KEY,
    SERPER_BASE_URL,
    SERPER_RESULTS_PER_QUERY,
    SERPER_TIMEOUT_SECONDS,
)
from text import registrable_domain

log = logging.getLogger("scout.search")

RETRIES = 2

# Web results that are never a product page, however well they rank.
_NON_PRODUCT_HOSTS = frozenset({
    "wikipedia.org", "reddit.com", "quora.com", "youtube.com", "facebook.com",
    "instagram.com", "pinterest.com", "tiktok.com", "x.com", "twitter.com",
    "nih.gov", "ncbi.nlm.nih.gov", "webmd.com", "healthline.com", "mayoclinic.org",
    "medicalnewstoday.com", "consumerreports.org", "nytimes.com", "forbes.com",
    "wirecutter.com", "news.google.com", "linkedin.com", "yelp.com",
})

# Paths that mark an index, an article or a search results page, not one product.
_NON_PRODUCT_MARKERS = (
    "/blog/", "/news/", "/article", "/guide", "/reviews/", "/category/",
    "/collections/all", "/search", "?q=", "&q=", "/s?k=", "/b?node=",
    "/sch/", "/browse/", "/shop/", "/deals", "/best-sellers", "/gp/bestsellers",
    "/c/", "/pl/", "_verified_products", "/directory", "/brands",
)

_REDIRECT_HOSTS = frozenset({"google.com", "google.co.uk", "googleadservices.com",
                             "bing.com", "duckduckgo.com", "shopping.google.com"})


class SearchError(Exception):
    def __init__(self, detail: str, retryable: bool):
        super().__init__(detail)
        self.detail = detail
        self.retryable = retryable


@dataclass
class Candidate:
    """One product a search surfaced, before anyone has read its page."""

    url: str
    title: str = ""
    snippet: str = ""
    merchant: str = ""
    price: str = ""
    rating: float = 0.0
    review_count: int = 0
    position: int = 0
    channel: str = ""
    product_id: str = ""
    query: str = ""
    # Filled in as duplicates from other searches are merged into this one.
    appearances: int = 1
    best_position: int = 0

    platform: str = field(default="", init=False)
    domain: str = field(default="", init=False)

    def __post_init__(self) -> None:
        self.domain = registrable_domain(self.url)
        # A shopping result has no address, so the merchant name is the only
        # platform signal it carries.
        self.platform = (platforms.detect(self.url) if self.url
                         else platforms.from_merchant(self.merchant))
        if not self.merchant:
            self.merchant = platforms.label_for(self.platform)
        self.best_position = self.best_position or self.position

    @property
    def has_commercial_signal(self) -> bool:
        return bool(self.price) or self.rating > 0


def looks_like_product(url: str) -> bool:
    """A cheap, conservative filter: articles and index pages are not products."""
    if not url:
        return False
    low = url.lower()
    host = low.split("//")[-1].split("/")[0].removeprefix("www.")
    if any(host == h or host.endswith("." + h) for h in _NON_PRODUCT_HOSTS):
        return False
    if any(host == h or host.endswith("." + h) for h in _REDIRECT_HOSTS):
        return False
    # A bare domain is a storefront home page, not a listing.
    path = low.split("//")[-1].split("/", 1)
    if len(path) < 2 or not path[1].split("?")[0].strip("/"):
        return False
    return not any(marker in low for marker in _NON_PRODUCT_MARKERS)


def _number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def from_shopping(items: list[dict], query: str) -> list[Candidate]:
    out: list[Candidate] = []
    for i, item in enumerate(items or [], start=1):
        title = (item.get("title") or "").strip()
        if not title:
            continue
        out.append(Candidate(
            url="",  # the link is a Google interstitial, never the product page
            title=title,
            merchant=(item.get("source") or "").strip(),
            price=(item.get("price") or "").strip(),
            rating=_number(item.get("rating")),
            review_count=_int(item.get("ratingCount")),
            position=_int(item.get("position")) or i,
            channel="shopping",
            product_id=str(item.get("productId") or ""),
            query=query,
        ))
    return out


def from_web(items: list[dict], query: str) -> list[Candidate]:
    out: list[Candidate] = []
    for i, item in enumerate(items or [], start=1):
        link = (item.get("link") or "").strip()
        if not link or not looks_like_product(link):
            continue
        # No price and no rating: an organic result carries neither.
        out.append(Candidate(
            url=link,
            title=(item.get("title") or "").strip(),
            snippet=(item.get("snippet") or "").strip(),
            position=_int(item.get("position")) or i,
            channel="web",
            query=query,
        ))
    return out


def _classify(response: httpx.Response) -> SearchError | None:
    code = response.status_code
    if code in (401, 403):
        return SearchError("serper: invalid API key", retryable=False)
    if code == 402:
        return SearchError("serper: out of credits", retryable=False)
    if code == 429 or code >= 500:
        return SearchError(f"serper: HTTP {code}", retryable=True)
    if code >= 400:
        return SearchError(f"serper: HTTP {code}: {response.text[:200]}", retryable=False)
    return None


def make_client() -> httpx.AsyncClient:
    """The one HTTP seam. Tests replace this to serve canned responses."""
    return httpx.AsyncClient(timeout=SERPER_TIMEOUT_SECONDS)


async def _post(client: httpx.AsyncClient, path: str, body: dict) -> dict:
    last: SearchError | None = None
    for attempt in range(RETRIES + 1):
        try:
            response = await client.post(
                f"{SERPER_BASE_URL.rstrip('/')}/{path}", json=body,
                headers={"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"})
        except httpx.HTTPError as exc:
            last = SearchError(f"serper: {type(exc).__name__}: {exc}", retryable=True)
        else:
            err = _classify(response)
            if err is None:
                return response.json()
            last = err
            if not err.retryable:
                raise err
        if attempt < RETRIES:
            await asyncio.sleep(random.uniform(0, 0.5 * 2 ** attempt))
    raise last  # type: ignore[misc]


async def search_all(queries: list[str], *, country: str, language: str) -> tuple[list[Candidate], int]:
    """
    Run every search on both channels. Returns (candidates, failed_calls).

    One failing call must not lose the others: a partial result is far better
    than none. Only when every call fails is it an error.
    """
    if not SERPER_API_KEY:
        raise SearchError("SERPER_API_KEY is not set", retryable=False)

    common = {"gl": country, "hl": language, "num": SERPER_RESULTS_PER_QUERY}

    async with make_client() as client:
        async def shopping(q: str) -> list[Candidate]:
            body = await _post(client, "shopping", {"q": q, **common})
            return from_shopping(body.get("shopping") or [], q)

        async def web(q: str) -> list[Candidate]:
            body = await _post(client, "search", {"q": q, **common})
            return from_web(body.get("organic") or [], q)

        tasks = [web(q) for q in queries] + [shopping(q) for q in queries]
        log.info("↗ serper %d calls for %d searches", len(tasks), len(queries))
        settled = await asyncio.gather(*tasks, return_exceptions=True)

    candidates: list[Candidate] = []
    failures: list[BaseException] = []
    for result in settled:
        if isinstance(result, BaseException):
            failures.append(result)
        else:
            candidates.extend(result)

    if not candidates and failures:
        first = failures[0]
        if isinstance(first, SearchError):
            raise first
        raise SearchError(f"serper: {first}", retryable=True) from first
    if failures:
        log.warning("serper: %d/%d calls failed — %s", len(failures), len(settled), failures[0])
    log.info("✓ serper %d raw results", len(candidates))
    return candidates, len(failures)
