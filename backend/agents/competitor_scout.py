"""
Competitor Scout Agent (Agent 3)
Finds the top competitor listings for the product, on whatever platform they sell.

The actual fetching lives in `providers/` so the data source can be swapped
without touching the graph. This node's job is to call it and log provenance —
which matters, because the whole product rests on these competitors being real.
"""
from __future__ import annotations

import logging
import time

from models.schemas import (
    CategoryClassification,
    CompetitorScoutResult,
)
from providers import fetch_competitors

log = logging.getLogger("listingiq.agent.competitor_scout")


async def scout_competitors(
    category: CategoryClassification,
    platform: str,
    brand_name: str = "",
    listing: dict | None = None,
    market: str = "",
) -> CompetitorScoutResult:
    """
    Fetch the top competitor listings via the configured provider.

    `listing` is the user's own title, bullets and description. The scout
    service writes shopper searches from it and judges which results are real
    rivals of it — a bare subcategory cannot tell capsules from gummies.
    `market` is the country the shopper searches from.
    """
    return await fetch_competitors(category, platform, brand_name, limit=10,
                                   listing=listing, market=market)


# ── LangGraph node wrapper ────────────────────────────────────
async def competitor_scout_node(state: dict) -> dict:
    """LangGraph node: finds the top competitor listings across platforms."""
    log.info("⚙ competitor_scout_node ENTER")
    t0 = time.perf_counter()

    category = state["category"]
    if isinstance(category, dict):
        category = CategoryClassification(**category)

    parsed = state.get("parsed_listing", {})
    if not isinstance(parsed, dict):
        parsed = parsed.model_dump()
    platform = parsed.get("platform", "")
    brand_name = parsed.get("brand_name", "")
    listing = {
        "title": parsed.get("original_title", ""),
        "bullets": parsed.get("original_bullets") or [],
        "description": parsed.get("original_description", ""),
    }

    listing_input = state.get("listing_input")
    market = (listing_input.get("market", "") if isinstance(listing_input, dict)
              else getattr(listing_input, "market", "")) or ""

    result = await scout_competitors(category, platform, brand_name, listing, market)
    log.info(
        "⚙ competitor_scout_node EXIT  %.1fs  %d listings  source=%s%s  query='%s'",
        time.perf_counter() - t0,
        len(result.listings),
        result.data_source,
        " (cached)" if result.from_cache else "",
        result.search_query,
    )
    return {"competitor_scout_result": result}
