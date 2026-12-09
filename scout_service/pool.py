"""
Step 3: turn every raw search hit into one pool of distinct products.

Ported from `backend/providers/discovery/merge.py`, stopping before the final
cut — choosing the top 10 is the reranker's job now. What this keeps is the
evidence a duplicate carries: a product that several shopper searches surfaced
is one a buyer is likely to meet, so each merged duplicate adds to
`appearances` and can improve `best_position`.

Where the dedupe rules disagree they **under-collapse on purpose**: two listings
of one product overstate the pool slightly, while merging two different products
from one brand deletes a real competitor.
"""
from __future__ import annotations

import logging

from search import Candidate
from text import (
    brand_key, distinctive_overlap, looks_like_article, title_similarity,
    token_containment,
)

log = logging.getLogger("scout.pool")

# A genuine cross-site match scores ~0.83; two SKUs from one brand ~0.5.
SAME_PRODUCT_THRESHOLD = 0.72
# Containment needed before a shopping entry is believed to describe a web result.
GRAFT_THRESHOLD = 0.6


def _absorb(kept: Candidate, dup: Candidate) -> None:
    """Fold a duplicate's evidence into the product it duplicates."""
    kept.appearances += dup.appearances
    kept.best_position = min(kept.best_position or 999, dup.best_position or 999)
    kept.price = kept.price or dup.price
    kept.rating = kept.rating or dup.rating
    kept.review_count = kept.review_count or dup.review_count
    kept.snippet = kept.snippet or dup.snippet


def exclude_own_brand(candidates: list[Candidate], brand_name: str) -> list[Candidate]:
    """
    Drop the user's own listings. Anchored to the start of the title, because a
    bare containment test deletes "Doctors Best Pure Magnesium" for brand "Pure".
    """
    brand_tokens = [t for t in (brand_name or "").strip().casefold().split() if t]
    if not brand_tokens:
        return list(candidates)

    n = len(brand_tokens)
    squashed = "".join(brand_tokens)
    kept = []
    for c in candidates:
        # A brand's own store is its own listing even when the title omits it.
        if len(squashed) >= 5:
            host = (c.domain or "").replace("-", "").replace(".", "")
            if squashed in host:
                continue
        title_tokens = c.title.casefold().replace(",", " ").replace("|", " ").split()
        leads = title_tokens[:n] == brand_tokens
        contiguous = n >= 2 and any(
            title_tokens[i:i + n] == brand_tokens
            for i in range(max(0, len(title_tokens) - n + 1)))
        if leads or contiguous:
            continue
        kept.append(c)
    return kept


def graft_shopping_metadata(
    candidates: list[Candidate], generic: frozenset[str] = frozenset(),
) -> tuple[list[Candidate], list[Candidate]]:
    """
    Move price, rating and reviews from shopping results onto matching web results.

    Returns (with_url, shopping_only). A grafted shopping result also counts as
    one more appearance of the web result it describes.
    """
    web = [c for c in candidates if c.url]
    shopping = [c for c in candidates if not c.url]
    used: set[int] = set()

    for c in web:
        if c.has_commercial_signal:
            continue
        best, best_score, best_i = None, 0.0, -1
        for i, s in enumerate(shopping):
            if i in used:
                continue
            score = token_containment(c.title, s.title)
            if score <= best_score:
                continue
            # Sharing the category term is not evidence; every title has it.
            distinctive = distinctive_overlap(c.title, s.title, generic)
            corroborated = bool(s.platform) and s.platform == c.platform
            if len(distinctive) >= 2 or (corroborated and distinctive):
                best, best_score, best_i = s, score, i

        if best is not None and best_score >= GRAFT_THRESHOLD:
            used.add(best_i)
            c.price = c.price or best.price
            c.rating = c.rating or best.rating
            c.review_count = c.review_count or best.review_count
            c.product_id = c.product_id or best.product_id
            c.appearances += 1
            # Only adopt the merchant name when the storefronts agree.
            if best.merchant and best.platform == c.platform:
                c.merchant = best.merchant

    return web, [s for i, s in enumerate(shopping) if i not in used]


def build_pool(
    candidates: list[Candidate],
    *,
    brand_name: str = "",
    generic: frozenset[str] = frozenset(),
    pool_max: int = 50,
    max_per_domain: int = 8,
) -> tuple[list[Candidate], dict[str, int]]:
    """Dedupe into distinct products, most-seen first. Returns (pool, report)."""
    report = {"considered": len(candidates), "own_brand": 0, "articles": 0,
              "duplicates": 0, "same_product": 0, "domain_capped": 0,
              "shopping_only": 0}

    pool = exclude_own_brand(candidates, brand_name)
    report["own_brand"] = len(candidates) - len(pool)

    with_url, shopping_only = graft_shopping_metadata(pool, generic)

    # Products we can link to first: the caller reads each page, and a product
    # with no address can only ever be shown, never scored.
    ordered = (sorted(with_url, key=lambda c: c.position or 999)
               + sorted(shopping_only, key=lambda c: c.position or 999))

    chosen: list[Candidate] = []
    by_url: dict[str, Candidate] = {}
    by_product_id: dict[str, Candidate] = {}
    by_brand_key: dict[tuple[str, str], Candidate] = {}

    for c in ordered:
        if looks_like_article(c.title):
            report["articles"] += 1
            continue

        url_key = c.url.split("?")[0].rstrip("/").casefold() if c.url else ""
        if url_key and url_key in by_url:
            _absorb(by_url[url_key], c)
            report["duplicates"] += 1
            continue

        if c.product_id and c.product_id in by_product_id:
            _absorb(by_product_id[c.product_id], c)
            report["duplicates"] += 1
            continue

        # Same brand on the same platform: a size or flavour variant.
        bkey = (c.platform, brand_key(c.title))
        if bkey[1] and bkey in by_brand_key:
            _absorb(by_brand_key[bkey], c)
            report["duplicates"] += 1
            continue

        # The same product on a different storefront.
        twin = next((o for o in chosen
                     if title_similarity(c.title, o.title) >= SAME_PRODUCT_THRESHOLD), None)
        if twin is not None:
            _absorb(twin, c)
            report["same_product"] += 1
            continue

        if url_key:
            by_url[url_key] = c
        if c.product_id:
            by_product_id[c.product_id] = c
        if bkey[1]:
            by_brand_key[bkey] = c
        chosen.append(c)

    # Products with a page first, then most-seen first. Shopping results recur
    # in almost every search, so ranking on appearances alone filled a live pool
    # with 37 of 50 products the caller could never read.
    chosen.sort(key=lambda c: (0 if c.url else 1, -c.appearances, c.best_position or 999))

    # A loose per-storefront cap so one marketplace cannot fill the whole pool.
    # The reranker applies the strict cap on the final set.
    capped: list[Candidate] = []
    per_domain: dict[str, int] = {}
    for c in chosen:
        domain = c.domain or f"merchant:{(c.merchant or '?').casefold()}"
        if per_domain.get(domain, 0) >= max_per_domain:
            report["domain_capped"] += 1
            continue
        per_domain[domain] = per_domain.get(domain, 0) + 1
        capped.append(c)
        if len(capped) >= pool_max:
            break

    report["shopping_only"] = sum(1 for c in capped if not c.url)
    log.info("pool: %d raw -> %d products (%d dup, %d same-product, %d own-brand, "
             "%d articles, %d capped)", report["considered"], len(capped),
             report["duplicates"], report["same_product"], report["own_brand"],
             report["articles"], report["domain_capped"])
    return capped, report
