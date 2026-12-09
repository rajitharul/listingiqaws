"""
Step 1: the searches a real shopper would type.

A fixed template ("best <subcategory>") finds what ranks for the category term.
A shopper does not search like that: they search by benefit, by problem, by form,
by store. Each of those surfaces a different slice of the market, and the
products that keep reappearing across them are the ones a buyer actually meets.

The model proposes the searches; Python cleans them. The user's own brand is
removed because a search for it finds the user, not their competitors.
"""
from __future__ import annotations

import logging
import re

from pydantic import BaseModel

import llm
from config import SCOUT_QUERY_MODEL
from models import Product

log = logging.getLogger("scout.queries")

MAX_WORDS = 8


class QueriesOut(BaseModel):
    queries: list[str]


def _prompt(product: Product, n: int, market: str, language: str) -> str:
    bullets = "\n".join(f"- {b}" for b in product.bullets[:6]) or "(none)"
    return f"""You are helping find a product's real competitors.

Write {n} different Google searches that a normal shopper would type when they
want to BUY a product like this one. Think of real people, not marketers.

The shopper is in {market}. Write the searches a shopper in {market} would type,
in {language}, using the stores, brands and words that are common there.

PRODUCT
Title: {product.title}
Brand: {product.brand or "(unknown)"}
Category: {product.category} / {product.subcategory}
Key points:
{bullets}

Cover a mix of how people really search:
- the plain product name ("magnesium glycinate capsules")
- the benefit or problem they want solved ("magnesium for sleep and cramps")
- "best ..." searches
- form, size or strength ("magnesium glycinate 400mg 120 capsules")
- a store name when shoppers in {market} would add one (a big local marketplace or pharmacy chain)
- a buying modifier ("... for women", "... vegan", "... third party tested") where it fits

Rules:
- Every search must be about buying THIS kind of product.
- Never include the brand "{product.brand}". We want other sellers.
- Lowercase, short (at most {MAX_WORDS} words), no quotes, no search operators.
"""


def clean(raw: list[str], brand: str, n: int) -> list[str]:
    """Drop the brand, empties, over-long searches and duplicates; keep order."""
    brand_re = (re.compile(r"\b" + re.escape(brand.strip()) + r"\b", re.I)
                if brand.strip() else None)
    out: list[str] = []
    seen: set[str] = set()
    for q in raw:
        q = re.sub(r"[\"'`]", "", q or "")
        if brand_re:
            q = brand_re.sub(" ", q)
        q = " ".join(q.split()[:MAX_WORDS]).strip().lower()
        if len(q) < 3 or q in seen:
            continue
        seen.add(q)
        out.append(q)
        if len(out) >= n:
            break
    return out


def fallback(product: Product) -> list[str]:
    """Plain searches built from the category, used when the model is unavailable."""
    term = (product.subcategory or product.category or product.title).strip()
    raw = [term, f"best {term}", f"buy {term}", f"{term} online"]
    return clean(raw, product.brand, len(raw))


async def generate(product: Product, n: int, usage: llm.Usage, *,
                   market: str = "United States", language: str = "English") -> tuple[list[str], str]:
    """Return (searches, source) where source is "llm" or "fallback"."""
    try:
        out = await llm.structured(
            model=SCOUT_QUERY_MODEL,
            response_model=QueriesOut,
            messages=[{"role": "user", "content": _prompt(product, n, market, language)}],
            max_tokens=600,
            temperature=0.4,
            usage=usage,
            caller="queries",
        )
        queries = clean(out.queries, product.brand, n)
        if queries:
            log.info("✓ %d shopper searches: %s", len(queries), queries)
            return queries, "llm"
        log.warning("query model returned nothing usable — using plain searches")
    except llm.LLMError as exc:
        log.warning("query model failed (%s) — using plain searches", exc)
    return fallback(product), "fallback"
