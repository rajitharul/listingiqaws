"""
Discovery through the scout service (`../scout_service`).

The service writes the searches a shopper would type, runs them, pools 25-50
products and has a model pick the closest rivals. What comes back is already
the final competitive set, in rank order — this module only translates it into
`Candidate`s for the extraction step, and records the tokens the service spent
against the current run so the account budget still sees them.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx

from agents.llm_client import CallUsage, get_usage
from config import SCOUT_SERVICE_KEY, SCOUT_SERVICE_TIMEOUT_SECONDS, SCOUT_SERVICE_URL
from providers import http as _http
from providers.base import ProviderError
from providers.discovery.base import Candidate

log = logging.getLogger("listingiq.providers.scout")


@dataclass
class ScoutResult:
    candidates: list[Candidate]
    queries: list[str]
    pool_size: int = 0
    rerank: str = ""
    report: dict[str, int] = field(default_factory=dict)
    market_name: str = ""


def _classify(response: httpx.Response) -> ProviderError | None:
    code = response.status_code
    if code == 401:
        return ProviderError("scout_service", "rejected SCOUT_SERVICE_KEY", retryable=False)
    if code == 503:
        return ProviderError("scout_service", _detail(response), retryable=True)
    if code >= 400:
        return ProviderError("scout_service", _detail(response), retryable=False)
    return None


def _detail(response: httpx.Response) -> str:
    try:
        return f"HTTP {response.status_code}: {response.json().get('detail', '')}"
    except ValueError:
        return f"HTTP {response.status_code}"


class ScoutServiceClient:
    name = "scout_service"

    async def find(self, product: dict, *, limit: int, country: str,
                   language: str) -> dict:
        """The service's full response, untranslated. Also used by the test tab."""
        if not SCOUT_SERVICE_KEY:
            raise ProviderError(self.name, "SCOUT_SERVICE_KEY is not set", retryable=False)

        url = f"{SCOUT_SERVICE_URL.rstrip('/')}/v1/find"
        try:
            async with _http.make_client(SCOUT_SERVICE_TIMEOUT_SECONDS) as client:
                body = await _http.request_json(
                    client, "POST", url,
                    provider=self.name,
                    classify=_classify,
                    json_body={"product": product, "limit": limit,
                               "country": country, "language": language},
                    headers={"X-Scout-Key": SCOUT_SERVICE_KEY},
                    # Each attempt spends two model calls and ~16 searches.
                    retries=1,
                )
        except ProviderError as e:
            if e.detail.startswith("connection error"):
                # The commonest cause by far: the service was never started.
                raise ProviderError(self.name, f"scout_service not reachable at {url} "
                                    "— is it running?", retryable=True) from e
            raise

        usage = body.get("usage") or {}
        ledger = get_usage()
        if ledger is not None:
            ledger.calls.append(CallUsage(
                caller="scout_service", model="scout_service",
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                duration_s=0.0, attempts=1,
            ))
        return body

    async def discover(self, product: dict, *, limit: int, country: str,
                       language: str) -> ScoutResult:
        body = await self.find(product, limit=limit, country=country, language=language)
        candidates = [
            Candidate(
                url=c.get("url") or "",
                title=c.get("title") or "",
                merchant=c.get("merchant") or "",
                price=c.get("price") or "",
                # The service sends null for what the search did not publish;
                # Candidate's convention for "unknown" is 0.
                rating=float(c.get("rating") or 0.0),
                review_count=int(c.get("review_count") or 0),
                position=int(c.get("rank") or i),
                channel=c.get("channel") or "",
            )
            for i, c in enumerate(body.get("competitors") or [], start=1)
        ]
        log.info("✓ scout_service %d competitors from a pool of %s (%d searches, rerank=%s)",
                 len(candidates), body.get("pool_size"), len(body.get("queries") or []),
                 body.get("rerank"))
        return ScoutResult(
            candidates=candidates,
            queries=list(body.get("queries") or []),
            pool_size=int(body.get("pool_size") or 0),
            rerank=body.get("rerank") or "",
            report=dict(body.get("report") or {}),
            market_name=body.get("market_name") or "",
        )
