# Developer notes

Practical things to know before changing this codebase. The full runbook is
`docs/OPERATIONS.md`; the release test plan is `docs/TEST_PLAN.md`.

## Running locally

```bash
# 1. Scout service
cd scout_service && venv/bin/python app.py            # :8200

# 2. Backend
cd backend && source venv/bin/activate && python main.py   # :8000 by default

# 3. Frontend
cd frontend && npm install && npm run dev             # :3000 by default
```

On the shared development server, ports 3000 and 8000 are already in use by
other projects. Use `PORT=8010 python main.py` for the backend,
`npm run dev -- -p 3100` for the frontend, and set `BACKEND_URL=http://localhost:8010`
in `frontend/.env.local`.

Create the first admin with
`python manage_accounts.py create-admin you@example.com` (it prompts for the
password).

## Configuration

- `backend/.env`: start from `.env.example`. `OPENAI_API_KEY` is required;
  `COMPETITOR_PROVIDER=web` needs the scout service plus `FIRECRAWL_API_KEY`.
- `scout_service/.env`: `SCOUT_SERVICE_KEY`, `OPENAI_API_KEY`, `SERPER_API_KEY`.
  The backend needs the same `SCOUT_SERVICE_KEY`.
- `frontend/.env.local`: `BACKEND_URL` only. Never put a key here.
- In production, variables come from Dokploy's **Environment** tab and
  `docker-compose.yml`. Database paths point at `/app/var`.

## Tests

All tests are offline: they stub OpenAI, Serper and Firecrawl and never spend
money. Each file is a plain script that prints checks and exits non-zero on
failure.

```bash
cd backend
for t in tests/test_*.py tests/check_schemas.py tests/smoke_resilience.py; do
  venv/bin/python "$t" > /dev/null && echo "PASS $t" || echo "FAIL $t"
done
cd ../scout_service && venv/bin/python tests/test_scout.py
```

Two ways tests have silently hit live, paid APIs while still passing:

- Code must call `_http.make_client(...)` through the module, never
  `from providers.http import make_client`. Tests patch the module attribute; a
  name bound at import escapes the stub.
- Suites that run the whole pipeline must pin `COMPETITOR_PROVIDER=llm`, or they
  read `backend/.env` and call the real scout service.

`backend/evals/` is different: it calls the real model to measure score
stability (`run_eval.py --mode scorer|full`). It costs money; run it
deliberately.

## Rules this codebase follows

1. **The model proposes; Python counts.** Any number shown to a customer is
   computed from data (`competitor_stats.py`, `benchmark_cohorts.py`) or
   labelled as a projection. Do not ask the model for a count, average or
   percentile.
2. **Same scorer for everything compared.** Competitors and rewrites go through
   `batch_scorer.py`, so their scores are comparable.
3. **Provenance on every competitor.** `data_source` and `provider_note` say
   where data came from. Never relabel estimated data as observed, or observed
   data as estimated.
4. **Model calls go through `structured_completion()`** in
   `agents/llm_client.py`, with a Pydantic response model from
   `models/llm_responses.py`. Do not call the OpenAI SDK directly.
5. **The backend is the security boundary.** The Next.js middleware is only a
   redirect for convenience. Every new `/api` route needs `CallerDep` or
   `AdminDep`.

## Common changes

**Add a rubric.** Create `backend/data/rubrics/<vertical>_<name>.json` modelled on
an existing one, then register the subcategory and any aliases in `_index.json`.
Run `tests/test_rubric_resolution.py`. Editing a rubric's `scoring_criteria`
automatically invalidates cached benchmarks, because the cache key includes a
hash of the rubric.

**Add a pipeline node.** Write `async def my_node(state) -> dict` in
`backend/agents/`, add its output key to `ListingIQState`, then `add_node` and
`add_edge` in `orchestrator.py`. Add it to `_AGENT_CATALOG` in `main.py`: the
backend refuses to start if the catalogue and the graph disagree. If it produces
user-facing output, extend `FullPipelineResponse` and `frontend/src/types`. In the
UI, add it to the stage list in `LoadingOverlay.tsx` and to the diagram in
`AgentVisualizer.tsx`.

**Change the database schema.** Edit `ensure_schema` in `store.py`.
`CREATE TABLE IF NOT EXISTS` does not alter an existing table, so a changed
column needs an explicit migration, plus a case in `tests/test_migration.py`.
The other suites start from an empty database and will not catch it.

**Change how competitors are discovered.** Bump `DISCOVERY_VERSION` in
`providers/__init__.py`, or results cached by the old logic will keep being
served as if the new logic had produced them.

**Add an admin doc page.** Add a Markdown file to `backend/admin_docs/` and a
line to `PAGES` in `admin_docs/__init__.py`.

## Deploying

1. Commit and push to `main` on GitLab (`coderem-group/contremanalyser`).
2. In Dokploy, open the `listingiq` compose app and press **Deploy**.
   Auto-deploy is not set up yet.
3. Check the **Deployments** log, then the site.

Data lives on the `backend-data` volume and survives redeploys. Admin commands
run in the backend container's terminal, from `/app`.

## Gotchas

- **Do not reintroduce parallel graph branches casually.** Fan-in errors are why
  the graph is sequential. See *LangGraph in ListingIQ*.
- **Uvicorn `reload=True` in `main.py`** is for local development only. The
  container starts uvicorn directly without it.
- **SSE through proxies.** Responses stream; anything that buffers responses
  between the browser and the backend breaks the live progress view.
- **`.env` files and `*.db` files are git-ignored** and excluded from Docker
  images. Production secrets live only in Dokploy.
- **Login is rate-limited per visitor IP** using `CF-Connecting-IP`. If the site
  is ever served without Cloudflare in front, unset `CLIENT_IP_HEADER`, or
  visitors can forge their IP.
- **The landing page `/` is public**; everything else needs a session.

## Known gaps

| Gap | Effect | Fix when needed |
|---|---|---|
| Limits are per process | Running two backends doubles every limit | Redis |
| SQLite on a local volume | Cannot share data across instances | Postgres |
| No checkpointer attached | A failed run restarts from step 1 | `AsyncSqliteSaver` on `/app/var` |
| Feedback and brand memory are in memory | Lost on restart; not used by the graph | Persist and wire into a node |
| `/health` checks nothing upstream | A dead OpenAI key still reports healthy | Readiness probe |
| No alert on provider credits | Runs silently fall back to estimates | Balance check and alert |
| README claims $0.03 per analysis | Unverified; contradicts the investor brief | Correct the README |
| Two product names | "Contrem Analyser" vs "ListingIQ" | Decide on one |
