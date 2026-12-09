"""
The competitor and benchmark caches, reached over HTTP.

When the pipeline runs in AgentCore Runtime it cannot open the backend's SQLite
file, so `cache.py` and `benchmark_cache.py` read and write through the
backend's `/internal/cache` routes instead (`CACHE_API_URL`). The rules about
what may be cached stay in those two modules and are checked again by the
route, so this is only transport.

A cache that cannot be reached is a miss, never a failed run: the run then pays
for a fresh fetch, which is what it would have done without a cache.
"""
from __future__ import annotations

import logging

import httpx

from config import CACHE_API_KEY, CACHE_API_URL
from providers import http as _http
from providers.base import ProviderError

log = logging.getLogger("listingiq.providers.cache_api")


def _classify(response: httpx.Response) -> ProviderError | None:
    if response.status_code == 200:
        return None
    return ProviderError("cache_api", f"HTTP {response.status_code}",
                         retryable=response.status_code == 429 or response.status_code >= 500)


async def _call(kind: str, op: str, body: dict) -> dict:
    async with _http.make_client(timeout=10.0) as client:
        return await _http.request_json(
            client, "POST", f"{CACHE_API_URL.rstrip('/')}/internal/cache/{kind}/{op}",
            provider="cache_api", classify=_classify, json_body=body,
            headers={"X-Cache-Key": CACHE_API_KEY}, retries=1,
        )


async def read(kind: str, key: str) -> str | None:
    """The cached JSON payload for `key`, or None on a miss or any failure."""
    try:
        return (await _call(kind, "read", {"key": key})).get("payload")
    except ProviderError as e:
        log.warning("Cache API read failed (%s), treating as a miss: %s", kind, e.detail)
        return None


async def write(kind: str, row: dict) -> None:
    """Store one entry. A failure is logged and otherwise ignored."""
    try:
        await _call(kind, "write", row)
    except ProviderError as e:
        log.warning("Cache API write failed (%s), not cached: %s", kind, e.detail)
