"""
The scout service end to end, fully offline: Serper and OpenAI are stubbed.

    python tests/test_scout.py
"""
import asyncio, json, os, pathlib, sys, types, zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["SCOUT_SERVICE_KEY"] = "test-key"
os.environ["SERPER_API_KEY"] = "sp-test"
os.environ["OPENAI_API_KEY"] = "sk-test"

import httpx

import app as app_mod
import llm
import queries
import search
from models import Product
from pool import build_pool
from rerank import Judgement, RerankOut, select
from queries import QueriesOut

results = []
def check(label, passed, detail=""):
    results.append(bool(passed))
    print(f"  {'ok  ' if passed else 'FAIL'} {label}{'  ' + str(detail) if detail else ''}")


PRODUCT = Product(
    title="MyBrand Magnesium Glycinate 400mg, 120 Capsules",
    brand="MyBrand", bullets=["Supports sleep", "Gentle on the stomach"],
    category="Minerals", subcategory="Magnesium Glycinate")

N_BRANDS = 40


def _domain(i: int) -> str:
    return ("www.amazon.com", "www.walmart.com", f"brand{i}.example")[i % 3]


def _url(i: int) -> str:
    d = _domain(i)
    return (f"https://{d}/dp/B{i:04d}" if "amazon" in d
            else f"https://{d}/ip/{i}" if "walmart" in d
            else f"https://{d}/products/magnesium")


def web_results(q: str) -> dict:
    """Each search sees 15 of 40 products, overlapping with the other searches."""
    k = zlib.crc32(q.encode()) % N_BRANDS
    organic = [{"title": f"Brand{i} Magnesium Glycinate 400mg Capsules", "link": _url(i),
                "snippet": f"Brand{i} chelated magnesium", "position": p + 1}
               for p, i in enumerate((k + j) % N_BRANDS for j in range(15))]
    organic += [
        {"title": "MyBrand Magnesium Glycinate", "link": "https://www.amazon.com/dp/OWN", "position": 16},
        {"title": "Magnesium - Wikipedia", "link": "https://en.wikipedia.org/wiki/Magnesium", "position": 17},
        {"title": "Best Magnesium Glycinate Supplements of 2026",
         "link": "https://mag.example/products/roundup", "position": 18},
        {"title": "Chewzy Magnesium Gummies for Kids", "link": "https://chewzy.example/products/gummies",
         "position": 19},
    ]
    return {"organic": organic}


SHOPPING = {"shopping": [
    {"title": "Brand0 Magnesium Glycinate 400mg Capsules", "source": "Amazon.com",
     "link": "https://www.google.com/search?ibp=oshop", "price": "$18.49",
     "rating": 4.6, "ratingCount": 52130, "position": 1},
    {"title": "Solo Shop Magnesium Bisglycinate Powder", "source": "Solo Shop",
     "link": "https://www.google.com/search?ibp=oshop", "price": "$22.00", "position": 2},
]}

CALLS = {"serper": 0, "llm": 0}
SERPER_BODIES: list[dict] = []
PROMPTS: dict[str, str] = {}


def serper(fail_status: int | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        CALLS["serper"] += 1
        if fail_status:
            return httpx.Response(fail_status, json={})
        body = json.loads(request.content)
        SERPER_BODIES.append(body)
        if request.url.path.endswith("/shopping"):
            return httpx.Response(200, json=SHOPPING)
        return httpx.Response(200, json=web_results(body["q"]))
    search.make_client = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle))


def fake_openai(*, query_list=None, fail_rerank=False, fail_queries=False):
    class _U:
        prompt_tokens, completion_tokens = 100, 20

    def _comp(parsed):
        msg = types.SimpleNamespace(parsed=parsed, refusal=None)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)], usage=_U())

    async def parse(**kw):
        CALLS["llm"] += 1
        fmt = kw["response_format"]
        PROMPTS[fmt.__name__] = kw["messages"][0]["content"]
        if fmt is QueriesOut:
            if fail_queries:
                raise RuntimeError("boom")
            return _comp(QueriesOut(queries=query_list or [
                "magnesium glycinate capsules", "magnesium for sleep",
                "best magnesium glycinate", "magnesium glycinate 400mg amazon"]))
        if fail_rerank:
            raise RuntimeError("boom")
        text = kw["messages"][0]["content"]
        lines = [l for l in text.splitlines() if l.startswith("[")]
        js = []
        for line in lines:
            i = int(line[1:line.index("]")])
            gummy = "gummies" in line.lower()
            js.append(Judgement(id=i, is_rival=not gummy, relevance=10 - i % 5,
                                reason="same form and dose"))
        # Things a real model gets wrong: an id that does not exist, and a repeat.
        js.append(Judgement(id=999, is_rival=True, relevance=10, reason="invented"))
        js.append(Judgement(id=0, is_rival=True, relevance=10, reason="repeat"))
        return _comp(RerankOut(judgements=js))

    client = types.SimpleNamespace(
        chat=types.SimpleNamespace(completions=types.SimpleNamespace(parse=parse)))
    llm.get_client = lambda: client


async def call(body: dict, key: str | None = "test-key") -> httpx.Response:
    headers = {"X-Scout-Key": key} if key is not None else {}
    transport = httpx.ASGITransport(app=app_mod.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://scout") as c:
        return await c.post("/v1/find", json=body, headers=headers)


BODY = {"product": PRODUCT.model_dump(), "limit": 10}


async def main():
    llm.LLM_MAX_RETRIES = 0

    print("\nshopper searches are cleaned")
    got = queries.clean(['"MyBrand magnesium glycinate"', "magnesium glycinate",
                         "Magnesium Glycinate", "", "a b c d e f g h i j k"], "MyBrand", 8)
    check("the user's brand is removed", all("mybrand" not in q for q in got), got)
    check("duplicates collapse, case-insensitively", got.count("magnesium glycinate") == 1, got)
    check("long searches are cut to 8 words", all(len(q.split()) <= 8 for q in got), got)
    check("empties are dropped", "" not in got)

    print("\nthe full request")
    serper(); fake_openai()
    CALLS.update(serper=0, llm=0)
    r = await call(BODY)
    check("200 OK", r.status_code == 200, r.text[:200])
    data = r.json()
    comps = data["competitors"]
    check("the model wrote the searches", data["queries_source"] == "llm")
    check("two Serper calls per search (web + shopping)",
          CALLS["serper"] == 2 * len(data["queries"]), CALLS["serper"])
    check("the pool is between 25 and 50 products", 25 <= data["pool_size"] <= 50,
          data["pool_size"])
    check("the reranker chose", data["rerank"] == "llm")
    check("at most `limit` competitors", 0 < len(comps) <= 10, len(comps))
    check("ranks are dense from 1", [c["rank"] for c in comps] == list(range(1, len(comps) + 1)))
    readable = [c for c in comps if c["url"] and c["relevance"] >= 6]
    check("readable close rivals come first",
          comps[:len(readable)] == readable, [(c["url"][:20], c["relevance"]) for c in comps])
    check("...and relevance never increases within them",
          all(a["relevance"] >= b["relevance"] for a, b in zip(readable, readable[1:])))
    per = {}
    for c in comps:
        per[c["domain"]] = per.get(c["domain"], 0) + 1
    check("no storefront has more than 4", max(per.values()) <= 4, per)
    check("the user's own listing is never returned",
          all("mybrand" not in c["title"].lower() and "OWN" not in c["url"] for c in comps))
    check("non-rivals (gummies) are dropped", all("gummies" not in c["title"].lower() for c in comps))
    check("articles and encyclopaedias never reach the list",
          all("wikipedia" not in c["url"] and "roundup" not in c["url"] for c in comps))
    check("invented ids are ignored", data["report"]["invalid_ids"] >= 2, data["report"])
    check("every pick has a reason", all(c["reason"] for c in comps))
    check("a product with a page link outranks one without",
          comps[0]["url"] != "", comps[0]["title"])
    pool_only, _ = build_pool(
        search.from_shopping(SHOPPING["shopping"], "q") * 3
        + search.from_web(web_results("q")["organic"], "q"),
        generic=frozenset({"magnesium", "glycinate"}))
    first_linkless = next(i for i, c in enumerate(pool_only) if not c.url)
    check("the pool lists every product with a page before any without",
          all(not c.url for c in pool_only[first_linkless:]))
    check("products seen in several searches are counted",
          any(c["appearances"] > 1 for c in comps))
    check("usage is reported for the caller's budget",
          data["usage"]["prompt_tokens"] == 200 and data["usage"]["completion_tokens"] == 40,
          data["usage"])
    web_only = [c for c in comps if c["channel"] == "web" and not c["price"]]
    check("a web result with no rating reports null, not 0",
          all(c["rating"] is None and c["review_count"] is None for c in web_only))

    print("\nshopping metadata is grafted onto the matching page")
    raw = (search.from_web([{"title": "Brand0 Magnesium Glycinate 400mg Capsules",
                             "link": _url(0), "position": 1}], "x")
           + search.from_web(web_results("x")["organic"], "x")
           + search.from_shopping(SHOPPING["shopping"], "x"))
    pool, report = build_pool(raw, brand_name="MyBrand",
                              generic=frozenset({"magnesium", "glycinate"}))
    b0 = next(c for c in pool if c.title.startswith("Brand0 "))
    check("price comes from shopping", b0.price == "$18.49", b0.price)
    check("rating comes from shopping", b0.rating == 4.6, b0.rating)
    check("the graft counts as another appearance", b0.appearances >= 2, b0.appearances)
    check("a shopping result with no matching page is kept without a URL",
          any(c.channel == "shopping" and not c.url for c in pool))

    print("\nduplicates across searches merge into one product")
    dup = (search.from_web(web_results("a")["organic"], "a")
           + search.from_web(web_results("a")["organic"], "b"))
    pool, report = build_pool(dup, generic=frozenset({"magnesium", "glycinate"}))
    check("the same URL from two searches is one product",
          len({c.url for c in pool}) == len(pool))
    check("...and it remembers it was seen twice",
          all(c.appearances >= 2 for c in pool if c.url), [c.appearances for c in pool][:3])

    print("\nthe selection step on its own")
    pool, _ = build_pool(search.from_web(web_results("z")["organic"], "z"),
                         generic=frozenset({"magnesium", "glycinate"}))
    picked, stats = select(pool, [Judgement(id=0, is_rival=False, relevance=9, reason="x"),
                                  Judgement(id=1, is_rival=True, relevance=42, reason="x")],
                           limit=10, max_per_domain=4)
    check("relevance is clamped to 0-10", picked[0].relevance == 10.0, picked[0].relevance)
    check("is_rival=false is honoured", stats["non_rivals"] == 1 and len(picked) == 1)
    linkless = search.from_shopping([{"title": "Zeta Magnesium Glycinate Tabs",
                                     "source": "Target", "price": "$9"}], "q")[0]
    picked, _ = select(pool[:1] + [linkless],
                       [Judgement(id=0, is_rival=True, relevance=6, reason="x"),
                        Judgement(id=1, is_rival=True, relevance=10, reason="x")],
                       limit=10, max_per_domain=4)
    check("a readable rival (6+) outranks a closer one with no page",
          picked[0].url and not picked[1].url, [(c.url[:20], c.relevance) for c in picked])

    print("\nthe market a shopper searches from")
    check("the default market is the United States",
          data["market"] == "us" and data["market_name"] == "United States", data["market"])
    serper(); fake_openai()
    SERPER_BODIES.clear()
    r = await call({**BODY, "country": "lk"})
    d = r.json()
    check("the market is echoed back", (d["market"], d["market_name"]) == ("lk", "Sri Lanka"),
          (d["market"], d["market_name"]))
    check("every Google call searches from Sri Lanka",
          SERPER_BODIES and all(b["gl"] == "lk" for b in SERPER_BODIES))
    check("...in English", all(b["hl"] == "en" for b in SERPER_BODIES))
    check("the search writer is told the market", "shopper is in Sri Lanka" in PROMPTS["QueriesOut"])
    check("the judge is told the market", "shopper is in Sri Lanka" in PROMPTS["RerankOut"])
    SERPER_BODIES.clear()
    await call({**BODY, "country": "de"})
    check("Germany searches in German",
          all((b["gl"], b["hl"]) == ("de", "de") for b in SERPER_BODIES))
    check("...and the search writer is asked for German", "in German" in PROMPTS["QueriesOut"])
    SERPER_BODIES.clear()
    r = await call({**BODY, "country": "UK"})
    check("'uk' is understood as Google's 'gb'",
          r.json()["market"] == "gb" and all(b["gl"] == "gb" for b in SERPER_BODIES))
    SERPER_BODIES.clear()
    r = await call({**BODY, "country": "ke"})
    check("an unlisted country still works, in English",
          r.status_code == 200 and all((b["gl"], b["hl"]) == ("ke", "en") for b in SERPER_BODIES))
    SERPER_BODIES.clear()
    await call({**BODY, "country": "de", "language": "en"})
    check("an explicit language wins", all(b["hl"] == "en" for b in SERPER_BODIES))

    print("\nwhen a model call fails")
    fake_openai(fail_rerank=True)
    r = await call(BODY)
    d = r.json()
    check("a reranker failure still answers", r.status_code == 200, r.text[:200])
    check("...says it fell back", d["rerank"] == "fallback")
    check("...with no invented relevance", all(c["relevance"] is None for c in d["competitors"]))
    check("...and still caps per storefront",
          max(sum(1 for c in d["competitors"] if c["domain"] == x["domain"])
              for x in d["competitors"]) <= 4)
    fake_openai(fail_queries=True)
    r = await call(BODY)
    d = r.json()
    check("a query-model failure uses plain searches", d["queries_source"] == "fallback", d["queries"])
    check("...without the user's brand", all("mybrand" not in q for q in d["queries"]))

    print("\nwhen search fails")
    fake_openai()
    serper(fail_status=402)
    r = await call(BODY)
    check("out of Serper credits is a 502 (retrying will not help)", r.status_code == 502, r.status_code)
    serper(fail_status=503)
    search.random.uniform = lambda a, b: 0.0
    r = await call(BODY)
    check("a Serper outage is a 503 (retrying may help)", r.status_code == 503, r.status_code)

    print("\nauthentication")
    serper()
    check("no key is refused", (await call(BODY, key=None)).status_code == 401)
    check("a wrong key is refused", (await call(BODY, key="nope")).status_code == 401)
    r = await call({"product": {"title": "x"}, "limit": 99})
    check("limit is bounded", r.status_code == 422, r.status_code)

    print()
    print(f"{sum(results)}/{len(results)} checks passed")
    print("SCOUT SERVICE PASS" if all(results) else "SCOUT SERVICE FAIL")
    return 0 if all(results) else 1


sys.exit(asyncio.run(main()))
