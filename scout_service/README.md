# Scout Service

Finds a product's real competitors the way a shopper would, then picks the
closest rivals. A standalone FastAPI service; ListingIQ calls it over HTTP, and
so can anything else that sends the shared key.

```
POST /v1/find
  1 queries.py  an LLM writes ~8 searches a real shopper would type
  2 search.py   each search runs on Google (web + shopping) via Serper
  3 pool.py     ~300 raw hits -> 25-50 distinct products (dedupe, no articles,
                no own brand, shopping prices grafted onto product pages)
  4 rerank.py   a second LLM judges every product; the 10 closest rivals return
```

Typical run: ~18 s, ~16 Serper calls, ~5-6k OpenAI tokens.

## Run

```bash
cd scout_service
python3 -m venv venv && venv/bin/pip install -r requirements.txt
cp .env.example .env        # set SCOUT_SERVICE_KEY, OPENAI_API_KEY, SERPER_API_KEY
venv/bin/python app.py      # 127.0.0.1:8200
```

ListingIQ's `backend/.env` needs the same `SCOUT_SERVICE_KEY`, and
`SCOUT_SERVICE_URL` if the service is not on `http://127.0.0.1:8200`.

## API

`POST /v1/find`, header `X-Scout-Key: <key>`

```json
{"product": {"title": "...", "brand": "...", "bullets": ["..."], "description": "...",
             "category": "Minerals", "subcategory": "Magnesium Glycinate"},
 "limit": 10, "country": "us", "language": "en"}
```

`country` is the **market**: where the shopper searches from (Google's `gl`, e.g.
`lk`, `gb`; `uk` is accepted). It sets Google's country and, unless `language` is
given, its interface language (`markets.py`: `de` searches in German). Both
models are told the market: the search writer uses local stores and phrasing,
and the judge drops products a shopper there cannot buy. An unlisted code still
works, in English.

Returns `competitors` (rank, url, title, merchant, domain, platform, price,
rating, review_count, channel, appearances, best_position, relevance, reason),
plus `market` / `market_name`, `queries`, `pool_size`, `considered`, `rerank` (`llm` or `fallback`),
`report` and `usage` (tokens, so the caller can charge them to its own budget).

| Status | Meaning |
|---|---|
| 401 | missing or wrong `X-Scout-Key` (also every request when no key is configured) |
| 502 | search failed in a way a retry will not fix (bad Serper key, out of credits, nothing found) |
| 503 | search is temporarily failing; a retry may succeed |

## Rules worth keeping

- **No platform input.** Shoppers search the whole web, so the service is never
  told where the seller lists. Steering searches toward the seller's own store
  would hand back a one-marketplace view of the competition.
- **Expect thin data in some markets.** Google Shopping returns little or nothing
  in some countries (Sri Lanka: ~50 raw results against ~370 for the US, and no
  prices). The pool then rests on web results; fewer prices and ratings is the
  honest outcome, not a bug.
- **What a search did not publish stays empty.** A web result has no rating:
  `rating` is `null`, never `0`.
- **Readable rivals first.** A rival with a page link and relevance ≥ 6 outranks a
  closer one with no link. Google Shopping links are interstitials, so those
  products can be shown but never read or scored by the caller.
- **The model judges, Python selects.** Invented or repeated ids are ignored and
  the per-storefront cap (`SCOUT_MAX_PER_DOMAIN`) is applied in code.
- **Degrade, don't fail.** If the query model fails, plain searches are used
  (`queries_source: fallback`). If the reranker fails, the pool's own order is
  used (`rerank: fallback`, `relevance: null`).

`text.py` and `platforms.py` are copies of `backend/normalize.py` and
`backend/providers/platforms.py`, so the service has no backend imports. Keep
them in step when matching rules change.

## Tests

```bash
venv/bin/python tests/test_scout.py   # offline: Serper and OpenAI are stubbed
```
