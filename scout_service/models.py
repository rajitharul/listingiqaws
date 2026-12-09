"""Request and response shapes for `POST /v1/find`."""
from __future__ import annotations

from pydantic import BaseModel, Field


class Product(BaseModel):
    """The product competitors are being found for."""
    title: str
    brand: str = ""
    bullets: list[str] = Field(default_factory=list)
    description: str = ""
    category: str = ""
    subcategory: str = ""
    # Deliberately no platform: a shopper searches the whole web, not the
    # seller's own store, so where the seller lists must not steer discovery.


class FindRequest(BaseModel):
    product: Product
    limit: int = Field(10, ge=1, le=20)
    # Where the shopper searches from: Google's country code (`gl`), e.g. "lk".
    country: str = "us"
    # Google's interface language (`hl`). Empty derives it from the country.
    language: str = ""


class Competitor(BaseModel):
    rank: int
    # Empty for a shopping result: Google Shopping gives no merchant address.
    url: str = ""
    title: str
    merchant: str = ""
    domain: str = ""
    platform: str = ""
    # What the search engine did not publish stays empty, never zero.
    price: str = ""
    rating: float | None = None
    review_count: int | None = None
    channel: str = ""
    # How many of the shopper searches surfaced this product.
    appearances: int = 1
    best_position: int = 0
    # The reranker's 0-10 judgement; None when ranking fell back to search order.
    relevance: float | None = None
    reason: str = ""


class FindResponse(BaseModel):
    competitors: list[Competitor]
    # The market searched, as a code and a name: "lk", "Sri Lanka".
    market: str
    market_name: str
    queries: list[str]
    # "llm" when the model wrote the searches, "fallback" when it could not.
    queries_source: str
    # Raw search hits, and the distinct products the reranker was shown.
    considered: int
    pool_size: int
    # "llm" when the reranker chose, "fallback" when search order was used.
    rerank: str
    report: dict[str, int]
    usage: dict[str, int]
