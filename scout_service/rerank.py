"""
Step 4: pick the closest real rivals from the pool.

Search order is not competition. A "magnesium glycinate" search ranks gummies,
a 3-pack bundle, a magnesium spray and a pill organiser next to the product
itself. The model is shown every product in the pool and judges each one: is
this something a shopper choosing the user's product would buy instead?

The model judges; Python selects. Ids the model invents are ignored, the
per-storefront cap is applied here, and ties go to the product shoppers met
most often — so the final list is reproducible from the judgements alone.
"""
from __future__ import annotations

import logging

from pydantic import BaseModel

import llm
from config import SCOUT_RERANK_MODEL
from models import Competitor, Product
from search import Candidate

log = logging.getLogger("scout.rerank")

# A rival at least this close whose page can be read outranks a closer one that
# cannot. The caller scores page copy, so an unreadable rival adds nothing to
# the benchmark; it only fills slots when there are not enough readable ones.
MIN_READABLE_RELEVANCE = 6


class Judgement(BaseModel):
    id: int
    is_rival: bool
    relevance: int
    reason: str


class RerankOut(BaseModel):
    judgements: list[Judgement]


def _line(i: int, c: Candidate, searches: int) -> str:
    parts = [f"[{i}] {c.title}", f"seller: {c.merchant or '?'}"
             + (f" ({c.domain})" if c.domain else "")]
    if c.price:
        parts.append(f"price: {c.price}")
    if c.rating:
        parts.append(f"rating: {c.rating}"
                     + (f" ({c.review_count:,} reviews)" if c.review_count else ""))
    parts.append(f"found in {min(c.appearances, searches)} of {searches} searches")
    parts.append("page link: " + ("yes" if c.url else "no"))
    if c.snippet:
        parts.append(f"snippet: {c.snippet[:160]}")
    return " | ".join(parts)


def _prompt(product: Product, pool: list[Candidate], searches: int, market: str) -> str:
    bullets = "\n".join(f"- {b}" for b in product.bullets[:6]) or "(none)"
    items = "\n".join(_line(i, c, searches) for i, c in enumerate(pool))
    return f"""You are judging which search results are REAL COMPETITORS of a product.

A real competitor is a product a shopper who is about to buy the product below
would seriously consider buying INSTEAD. Judge every item.

The shopper is in {market}. Only products they can actually buy in {market}
count: a listing only sold in another country is not a rival here. Among equally
close rivals, prefer stores that sell in {market}.

THE PRODUCT
Title: {product.title}
Brand: {product.brand or "(unknown)"}
Category: {product.category} / {product.subcategory}
Key points:
{bullets}

SEARCH RESULTS
{items}

For each item give:
- is_rival: true only if it is a single product of the same type and form that
  a seller is offering for sale. False for: the same brand as the product above,
  a different product type or form (e.g. gummies vs capsules when the product is
  capsules, unless shoppers treat them as swaps), bundles or multi-packs of
  unrelated items, accessories, articles, reviews, category or search pages.
- relevance: 0-10. How close a substitute it is. 10 = a shopper would compare
  them side by side. Among close substitutes, give more to products shoppers see
  more often (found in more searches, many reviews).
- reason: at most 15 words, plain English.

"page link" says whether we can open that product's page. Judge relevance on
the product alone; do not raise or lower it for the link.

Use the ids exactly as given. Judge every item once."""


def _to_competitor(rank: int, c: Candidate, relevance: float | None, reason: str) -> Competitor:
    return Competitor(
        rank=rank, url=c.url, title=c.title, merchant=c.merchant, domain=c.domain,
        platform=c.platform, price=c.price,
        # Absent stays absent: a web result has no rating, which is not a 0.
        rating=c.rating or None, review_count=c.review_count or None,
        channel=c.channel, appearances=c.appearances, best_position=c.best_position,
        relevance=relevance, reason=reason,
    )


def _domain(c: Candidate) -> str:
    return c.domain or f"merchant:{(c.merchant or '?').casefold()}"


def select(
    pool: list[Candidate], judgements: list[Judgement], *, limit: int, max_per_domain: int,
) -> tuple[list[Competitor], dict[str, int]]:
    """Turn the model's judgements into the final ranked list."""
    seen: set[int] = set()
    rivals: list[tuple[Judgement, Candidate]] = []
    stats = {"invalid_ids": 0, "non_rivals": 0, "final_domain_capped": 0}
    for j in judgements:
        if j.id in seen or not 0 <= j.id < len(pool):
            stats["invalid_ids"] += 1
            continue
        seen.add(j.id)
        if not j.is_rival:
            stats["non_rivals"] += 1
            continue
        rivals.append((j, pool[j.id]))

    def key(jc):
        rel = max(0, min(10, jc[0].relevance))
        readable = bool(jc[1].url) and rel >= MIN_READABLE_RELEVANCE
        return (0 if readable else 1, -rel, -jc[1].appearances, jc[1].best_position or 999)

    rivals.sort(key=key)

    out: list[Competitor] = []
    per_domain: dict[str, int] = {}
    for j, c in rivals:
        d = _domain(c)
        if per_domain.get(d, 0) >= max_per_domain:
            stats["final_domain_capped"] += 1
            continue
        per_domain[d] = per_domain.get(d, 0) + 1
        out.append(_to_competitor(len(out) + 1, c, float(max(0, min(10, j.relevance))),
                                  j.reason.strip()))
        if len(out) >= limit:
            break
    return out, stats


def by_search_order(pool: list[Candidate], *, limit: int, max_per_domain: int) -> list[Competitor]:
    """The pool's own order (most-seen first), used when the reranker is unavailable."""
    out: list[Competitor] = []
    per_domain: dict[str, int] = {}
    for c in sorted(pool, key=lambda c: 0 if c.url else 1):  # stable: keeps pool order
        d = _domain(c)
        if per_domain.get(d, 0) >= max_per_domain:
            continue
        per_domain[d] = per_domain.get(d, 0) + 1
        out.append(_to_competitor(len(out) + 1, c, None, "ranked by search results"))
        if len(out) >= limit:
            break
    return out


async def rerank(
    product: Product, pool: list[Candidate], *, searches: int, limit: int,
    max_per_domain: int, usage: llm.Usage, market: str = "United States",
) -> tuple[list[Competitor], str, dict[str, int]]:
    """Returns (competitors, mode, stats). mode is "llm" or "fallback"."""
    try:
        out = await llm.structured(
            model=SCOUT_RERANK_MODEL,
            response_model=RerankOut,
            messages=[{"role": "user", "content": _prompt(product, pool, searches, market)}],
            # ~40 tokens per judgement, for up to 50 products, with headroom.
            max_tokens=4000,
            temperature=0.0,
            usage=usage,
            caller="rerank",
        )
    except llm.LLMError as exc:
        log.warning("reranker failed (%s) — using search order", exc)
        return by_search_order(pool, limit=limit, max_per_domain=max_per_domain), "fallback", {}

    picked, stats = select(pool, out.judgements, limit=limit, max_per_domain=max_per_domain)
    log.info("✓ rerank: %d judged, %d rivals kept, %d non-rivals, %d invalid ids",
             len(out.judgements), len(picked), stats["non_rivals"], stats["invalid_ids"])
    return picked, "llm", stats
