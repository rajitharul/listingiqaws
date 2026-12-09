"""
Offline tests for POST /api/scout/find — the scout service on its own.

The service is stubbed at the HTTP seam. What matters here is the route's own
contract: login required, the service's answer passed through untouched, its
tokens billed to the caller, and a service failure surfaced as a 502.
"""
import asyncio, json, os, pathlib, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_tmp = tempfile.TemporaryDirectory()
os.environ["AUTH_DB_PATH"] = str(pathlib.Path(_tmp.name) / "auth.db")
os.environ["AUTH_ENABLED"] = "true"
os.environ.setdefault("OPENAI_API_KEY", "sk-test-not-a-real-key")
os.environ["SCOUT_SERVICE_KEY"] = "sc-test"

import httpx
import accounts
import providers.http as phttp
import quota

results = []
def check(label, passed, detail=""):
    results.append(bool(passed))
    print(f"  {'ok  ' if passed else 'FAIL'} {label}{'  ' + str(detail) if detail else ''}")


ANSWER = {
    "competitors": [{"rank": 1, "url": "https://www.amazon.com/dp/B1", "title": "Rival",
                     "relevance": 9, "reason": "same form", "appearances": 4}],
    "queries": ["magnesium glycinate capsules"], "queries_source": "llm",
    "considered": 120, "pool_size": 34, "rerank": "llm", "report": {},
    "usage": {"prompt_tokens": 4000, "completion_tokens": 1000},
}
SENT = []


def stub(status=200, body=ANSWER):
    def handle(request: httpx.Request) -> httpx.Response:
        SENT.append(json.loads(request.content))
        return httpx.Response(status, json=body)
    phttp.make_client = lambda timeout=30.0: httpx.AsyncClient(
        timeout=timeout, transport=httpx.MockTransport(handle))


BODY = {"title": "MyBrand Magnesium Glycinate 400mg", "brand": "MyBrand",
        "bullets": ["Supports sleep"], "subcategory": "Magnesium Glycinate"}


async def main():
    from main import app
    phttp.DEFAULT_BASE_DELAY = phttp.DEFAULT_MAX_DELAY = 0.0
    t = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=t, base_url="http://t") as c:
        print("\nauthentication")
        r = await c.post("/api/scout/find", json=BODY)
        check("no session is refused", r.status_code == 401, r.status_code)

        user = await accounts.create_account("u@x.com", "supersecret123")
        r = await c.post("/api/auth/login", json={"email": "u@x.com", "password": "supersecret123"})
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"

        print("\nthe service's answer comes back untouched")
        stub()
        r = await c.post("/api/scout/find", json=BODY)
        check("200 OK", r.status_code == 200, r.text[:200])
        check("searches, pool and reasons are all there",
              r.json()["queries"] == ANSWER["queries"] and r.json()["pool_size"] == 34
              and r.json()["competitors"][0]["reason"] == "same form")
        sent = SENT[-1]["product"]
        check("with no market chosen, the default is searched",
              SENT[-1]["country"] == "us", SENT[-1]["country"])
        r = await c.post("/api/scout/find", json={**BODY, "market": "lk"})
        check("the chosen market reaches the service", SENT[-1]["country"] == "lk",
              SENT[-1]["country"])
        check("the form fields reach the service",
              (sent["title"], sent["brand"], sent["subcategory"], sent["bullets"])
              == (BODY["title"], "MyBrand", "Magnesium Glycinate", ["Supports sleep"]), sent)

        print("\nbilling")
        today = await quota.get_usage_today(user.account_id)
        check("the service's tokens are billed to the caller",
              today["tokens"] == 10000, today)

        print("\nfailures")
        stub(status=502, body={"detail": "serper: out of credits"})
        r = await c.post("/api/scout/find", json=BODY)
        check("a service failure is a 502 with the reason",
              r.status_code == 502 and "out of credits" in r.json()["detail"], r.text[:200])
        r = await c.post("/api/scout/find", json={**BODY, "subcategory": ""})
        check("a subcategory is required", r.status_code == 422, r.status_code)

    print()
    print(f"{sum(results)}/{len(results)} checks passed")
    print("SCOUT ROUTE PASS" if all(results) else "SCOUT ROUTE FAIL")
    return 0 if all(results) else 1


sys.exit(asyncio.run(main()))
