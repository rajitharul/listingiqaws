"""
Scout service — finds a product's real competitors the way a shopper would.

    POST /v1/find
      1 queries.py  the model writes the searches real shoppers type
      2 search.py   every search runs on Google (web + shopping) via Serper
      3 pool.py     raw hits -> 25-50 distinct products, most-seen first
      4 rerank.py   the model judges each one; the closest rivals are returned

Run:  uvicorn app:app --host 127.0.0.1 --port 8200
"""
from __future__ import annotations

import hmac
import logging
import time

from fastapi import FastAPI, Header, HTTPException

import llm
import markets
import pool as pool_mod
import queries as queries_mod
import rerank as rerank_mod
import search
from config import (
    HOST, PORT, SCOUT_MAX_PER_DOMAIN, SCOUT_POOL_MAX, SCOUT_QUERY_COUNT, SCOUT_SERVICE_KEY,
)
from models import FindRequest, FindResponse
from text import significant_tokens

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("scout")

if not SCOUT_SERVICE_KEY:
    log.warning("SCOUT_SERVICE_KEY is not set — every request will be refused")

app = FastAPI(title="Scout Service", version="1.0.0")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


def _authorise(key: str) -> None:
    if not SCOUT_SERVICE_KEY or not hmac.compare_digest(key.encode(), SCOUT_SERVICE_KEY.encode()):
        raise HTTPException(401, "invalid or missing X-Scout-Key")


async def find(req: FindRequest) -> FindResponse:
    product = req.product
    usage = llm.Usage()
    t0 = time.perf_counter()
    country = markets.normalise(req.country) or "us"
    market = markets.name_for(country)

    queries, queries_source = await queries_mod.generate(
        product, SCOUT_QUERY_COUNT, usage,
        market=market, language=markets.search_language_for(country))
    raw, failed_calls = await search.search_all(
        queries, country=country, language=req.language or markets.language_for(country))

    pool, report = pool_mod.build_pool(
        raw,
        brand_name=product.brand,
        # Tokens every product in the category shares; matching on them alone
        # is not evidence that two titles describe the same product.
        generic=significant_tokens(product.subcategory or product.category),
        pool_max=SCOUT_POOL_MAX,
        max_per_domain=SCOUT_MAX_PER_DOMAIN * 2,
    )
    if not pool:
        raise search.SearchError(
            f"no products found for {product.subcategory or product.title!r} "
            f"(considered {len(raw)})", retryable=False)

    competitors, mode, stats = await rerank_mod.rerank(
        product, pool, searches=len(queries), limit=req.limit,
        max_per_domain=SCOUT_MAX_PER_DOMAIN, usage=usage, market=market)

    log.info("✓ find %.1fs [%s]: %d searches -> %d raw -> %d pool -> %d competitors (%s)",
             time.perf_counter() - t0, country, len(queries), len(raw), len(pool),
             len(competitors), mode)
    return FindResponse(
        competitors=competitors,
        market=country,
        market_name=market,
        queries=queries,
        queries_source=queries_source,
        considered=len(raw),
        pool_size=len(pool),
        rerank=mode,
        report={**report, **stats, "failed_search_calls": failed_calls},
        usage=usage.as_dict(),
    )


@app.post("/v1/find", response_model=FindResponse)
async def find_route(req: FindRequest, x_scout_key: str = Header("")) -> FindResponse:
    _authorise(x_scout_key)
    try:
        return await find(req)
    except search.SearchError as exc:
        # 503 tells the caller a retry may succeed; 502 says it will not.
        raise HTTPException(503 if exc.retryable else 502, exc.detail) from exc


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)
