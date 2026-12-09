"""
Competitor provider selection.

`COMPETITOR_PROVIDER` chooses the source. Live results are cached by
subcategory; estimated results never are, so a temporary outage cannot leave
estimated data masquerading as real for the rest of the TTL.

If the live provider fails and `COMPETITOR_ALLOW_FALLBACK` is on, the run
continues with estimated data — but `data_source` and `provider_note` record
exactly that, and the UI labels it. A degraded, honestly-labelled answer is
better than a failed 60-second run; silently passing estimates off as observed
data is not.
"""
from __future__ import annotations

import hashlib
import json
import logging

from config import COMPETITOR_ALLOW_FALLBACK, COMPETITOR_PROVIDER, SCOUT_COUNTRY
from models.schemas import (
    CategoryClassification,
    CompetitorScoutResult,
)
from providers import cache, platforms
from providers.base import CompetitorProvider, ProviderError
from providers.llm import LLMProvider
from providers.rainforest import RainforestProvider
from providers.web import WebSearchProvider

log = logging.getLogger("listingiq.providers")

_PROVIDERS: dict[str, type] = {
    "web": WebSearchProvider,          # scout service discovery, any platform
    "rainforest": RainforestProvider,  # Amazon only, still supported
    "llm": LLMProvider,                # estimates: development and fallback
}


def get_provider(name: str | None = None) -> CompetitorProvider:
    key = (name or COMPETITOR_PROVIDER).lower()
    if key not in _PROVIDERS:
        raise ValueError(
            f"Unknown COMPETITOR_PROVIDER {key!r}. Options: {', '.join(_PROVIDERS)}")
    return _PROVIDERS[key]()


# Bumped when discovery changes, so results cached by the old logic are not
# served as if the new logic had produced them. 2 = the scout service.
DISCOVERY_VERSION = 2


def discovery_fingerprint(category: CategoryClassification, platform: str, limit: int,
                          market: str = "") -> str:
    """
    Identity of what was *asked for*, not of the searches generated for it.

    The searches are written by a model and differ on every run; keying on them
    would make almost every lookup a miss and quietly destroy the cache hit rate
    the unit economics depend on. So the fingerprint covers the stable inputs only.
    The market is one of them: Sri Lanka's competitors are not the US's.
    """
    payload = json.dumps({
        "subcategory": category.subcategory.strip().lower(),
        "platform": platforms.canonical(platform),
        "limit": limit,
        "country": (market or SCOUT_COUNTRY).strip().lower(),
        "v": DISCOVERY_VERSION,
    }, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


async def fetch_competitors(
    category: CategoryClassification,
    platform: str,
    brand_name: str = "",
    limit: int = 10,
    *,
    listing: dict | None = None,
    market: str = "",
) -> CompetitorScoutResult:
    """Fetch competitors via the configured provider, with cache and fallback."""
    provider = get_provider()

    # The cache key is the identity of what was asked for. For a single
    # marketplace that genuinely is (platform, subcategory), so those providers
    # keep the original key and their existing entries stay valid. Web
    # discovery can return a different set for the same pair — a different
    # limit or country — so it adds a fingerprint of the request.
    key = ""
    if isinstance(provider, WebSearchProvider):
        key = discovery_fingerprint(category, platform, limit, market)

    cached = await cache.get(platform, category.subcategory, key)
    if cached is not None:
        log.info("competitor cache HIT for %s/%s (%d listings)",
                 platform, category.subcategory, len(cached.listings))
        return cached.model_copy(update={"from_cache": True})

    try:
        result = await _call(provider, category, platform, brand_name, limit, listing, market)
    except ProviderError as e:
        if provider.name == LLMProvider.name or not COMPETITOR_ALLOW_FALLBACK:
            raise
        log.error("Provider %s failed (%s) — falling back to estimated data",
                  provider.name, e)
        result = await LLMProvider().fetch(category, platform, brand_name, limit)
        result = result.model_copy(update={
            "provider_note": (
                f"{provider.name} unavailable ({e.detail}); these competitors are "
                "AI-estimated, not observed marketplace data"
            )
        })
        return result

    await cache.put(platform, category.subcategory, result, key)
    return result


async def _call(provider, category, platform, brand_name, limit, listing, market):
    """
    Invoke a provider, passing the user's listing to those that can use it.

    Only the web provider sends the listing to the scout service, which writes
    shopper searches from it and judges rivals against it; the others take the
    subcategory alone. Passing it conditionally keeps the shared protocol narrow.
    """
    if isinstance(provider, WebSearchProvider):
        return await provider.fetch(category, platform, brand_name, limit,
                                    listing=listing, market=market)
    return await provider.fetch(category, platform, brand_name, limit)
