# System architecture

ListingIQ scores a product listing against its real competitors, explains the
gaps, and writes improved versions. It runs as **three services** plus a set of
paid external APIs.

## At a glance

```
 Browser
    │  HTTPS
    ▼
 Cloudflare edge ──► cloudflared tunnel (on the host)
                          │ http://localhost:80
                          ▼
                     Traefik (Dokploy)
                          │ Host: listingiq.coderemagents.space
                          ▼
 ┌──────────────── docker compose network ─────────────────┐
 │                                                          │
 │  frontend  (Next.js 15, :3000)                           │
 │    pages + /api/* route handlers (server-side proxy)     │
 │        │ BACKEND_URL=http://backend:8000                 │
 │        ▼                                                 │
 │  backend   (FastAPI + LangGraph, :8000)                  │
 │    auth · quotas · 10-node pipeline · SSE · admin API    │
 │        │ SCOUT_SERVICE_URL=http://scout:8200             │
 │        ▼                                                 │
 │  scout     (FastAPI, :8200)                              │
 │    competitor discovery: queries → search → pool → rank  │
 │                                                          │
 │  volume backend-data → /app/var  (SQLite files)          │
 └──────────────────────────────────────────────────────────┘
        │                         │
        ▼                         ▼
   OpenAI · Firecrawl        OpenAI · Serper (Google)
   Rainforest (optional)
   LangSmith (optional)
```

Only the frontend is reachable from outside. The backend and the scout service
have no public route; they are addressed by service name inside the compose
network.

## The three services

| Service | Code | Responsibility |
|---|---|---|
| **frontend** | `frontend/` | Next.js App Router UI. Every browser call goes to its own `/api/*` route handlers, which forward to the backend with the session cookie. The browser never talks to the backend directly. |
| **backend** | `backend/` | FastAPI. Accounts, sessions, API keys, quotas, the LangGraph pipeline, server-sent events (SSE) for live progress, and the admin API. |
| **scout** | `scout_service/` | Stand-alone competitor finder. Writes the searches a shopper would type, runs them on Google via Serper, pools 25–50 products and has a model pick the 10 closest rivals. Protected by a shared key (`X-Scout-Key`). |

## Frontend routes

| Route | Who | What |
|---|---|---|
| `/` | public | Landing page |
| `/login` | public | Sign-in |
| `/app` | signed in | Analyse a listing; results stream in stage by stage |
| `/app/scout` | signed in | Run competitor discovery on its own |
| `/admin` | admin | Accounts, limits, API keys |
| `/admin/docs` | admin | This documentation |

`src/middleware.ts` redirects visitors without a session cookie to `/login`.
That is a convenience only. **The backend is the security boundary**: every
`/api` route checks the session or API key itself, and admin routes require the
admin role.

## Request flow of one analysis

1. The browser posts the listing to `/api/pipeline/stream` on the frontend.
2. The frontend's catch-all route handler (`src/app/api/[...path]/route.ts`)
   forwards it to the backend with the session cookie.
3. The backend resolves the caller (`auth.py`), checks rate, concurrency and
   token budget (`quota.py`), then runs the LangGraph pipeline.
4. After each node finishes, the backend emits a `node_complete` SSE event. The
   UI uses these to animate the stage list.
5. At the end it emits one `result` event carrying the full
   `FullPipelineResponse`, or an `error` event naming the nodes that completed.
6. Token usage for the run is charged to the account's daily budget, and the
   score is written to the scoring history.

A typical run takes about a minute. Most of that is model calls and reading
competitor pages.

## The pipeline (10 nodes, sequential)

Defined in `backend/agents/orchestrator.py`.

| # | Node | Does | Writes to state |
|---|---|---|---|
| 1 | `input_parser` | Normalises text; extracts product type, ingredients, claims, format; detects platform | `parsed_listing` |
| 2 | `category_classifier` | Maps to vertical › category › subcategory; loads the pre-built rubric, or generates one | `category`, `rubric` |
| 3 | `competitor_scout` | Fetches ~10 real competitor listings through `providers/` | `competitor_scout_result` |
| 4 | `competitor_analyzer` | Model proposes patterns; **Python counts** frequencies and statistics | `competitor_analysis` |
| 5 | `competitor_scorer` | Scores every competitor on the same rubric; builds two cohorts | `competitor_benchmark`, `competitor_benchmark_all`, `benchmark_cohorts` |
| 6 | `listing_analyzer` | Checks the user's listing against each rubric dimension | `listing_analysis` |
| 7 | `benchmark_scorer` | Scores the listing 0–10 per dimension; gaps and percentiles against the measured benchmark | `scores` |
| 8 | `recommendation_engine` | Quick wins and strategic moves, with exact copy and evidence | `recommendations` |
| 9 | `rewrite_generator` | Three rewrites: keyword-optimised, benefit-led, trust-forward | `rewrites` |
| 10 | `rewrite_verifier` | Re-scores the rewrites with the same scorer used on competitors | `rewrites` (verified scores) |

See *LangGraph in ListingIQ* for why this is sequential.

## Where competitors come from

`COMPETITOR_PROVIDER` selects the source (`backend/providers/__init__.py`):

| Value | Source | Use |
|---|---|---|
| `web` | Scout service for discovery, then each page is read where it lives | **Production default** |
| `rainforest` | Amazon search + product API | Amazon only, still supported |
| `llm` | Model-recalled listings | Development and labelled fallback only |

With `web`, discovery returns *candidates* (URL, merchant, price, rating). The
extraction layer (`providers/extract/`) then reads each page: Firecrawl for any
site, a product API reader for Amazon pages, and structured data where the page
has it. Pages that cannot be read are kept in the list but **excluded from the
benchmark**, so a failed read is never graded as a weak listing.

If the live provider fails and `COMPETITOR_ALLOW_FALLBACK=true`, the run
continues on model estimates, labelled `llm_knowledge`, with a warning banner in
the UI. Estimated data is never cached.

## Data stores

All persistent data is SQLite, on the `backend-data` volume at `/app/var`.

| File | Tables / contents |
|---|---|
| `auth.db` | `accounts`, `sessions`, `api_keys`, `daily_usage`, `competitor_cache`, `benchmark_cache` |
| `scoring_history.db` | `scoring_history`: one row per scored run, per brand |

Held **in process memory only**, so lost on restart and not shared between
instances:

- Request-rate, concurrency and login-failure counters (`quota.py`)
- Feedback log and brand memory (`agents/feedback_memory.py`)

`SQLITE_CHECKPOINT_PATH` is configured, but **no LangGraph checkpointer is
attached**, so pipeline state is not persisted between steps.

## Caching

Discovery and benchmark scoring are the expensive steps, so both are cached per
subcategory and shared across all accounts:

- **Competitor cache** keyed by a fingerprint of subcategory, platform, limit,
  market and `DISCOVERY_VERSION`. TTL `COMPETITOR_CACHE_TTL_HOURS` (24 h).
- **Benchmark cache** keyed by the competitor set plus a hash of the rubric, so
  editing a rubric's scoring criteria invalidates old benchmarks automatically.

The second analysis in a subcategory is therefore much cheaper and faster than
the first.

## Security and limits

| Control | Where | Notes |
|---|---|---|
| Session cookie `liq_session` | `accounts.py`, frontend login route | httpOnly, SameSite=Lax, Secure in production; 7-day TTL |
| API keys | `auth.py` | `X-API-Key` or `Authorization: Bearer`; per account; revocable |
| Roles | `auth.py` | `admin` and `member`; `AdminDep` guards admin routes |
| Per-account quotas | `quota.py` | Requests/min, concurrent runs, tokens/day |
| Global token breaker | `quota.py` | `GLOBAL_DAILY_TOKEN_LIMIT` across the service |
| Login rate limit | `quota.py`, `main.py` | 10 failed sign-ins per visitor IP per 15 min; IP from `CF-Connecting-IP` |
| Auth always on | `docker-compose.yml` | `AUTH_ENABLED` pinned to `true` |

## Deployment

- Source: GitLab `coderem-group/contremanalyser`, branch `main`.
- Dokploy builds `docker-compose.yml`: one image per service from its folder's
  `Dockerfile`.
- Public hostname `listingiq.coderemagents.space` is a Cloudflare tunnel route to
  Traefik on `localhost:80`. TLS ends at Cloudflare; the Dokploy domain has
  HTTPS off.
- Deploys are manual: push to `main`, then press **Deploy** in Dokploy.
- Optionally the agent work runs in AWS AgentCore Runtime instead of the backend
  (`AGENTCORE_RUNTIME_ARN`); see *AgentCore in ListingIQ*.
- Health checks: each service exposes `/health`. Compose starts the backend only
  once the scout service is healthy, and the frontend once the backend is.
- Runs as a **single instance**. Rate limits and SQLite are per process, so
  scaling out needs Redis and Postgres first.
