"""
Offline tests for running the agent work in AgentCore Runtime.

No AWS. The Runtime entrypoint (`agentcore_app.invoke`) runs in-process with
the model stubbed, in a separate context so its usage ledger and capture state
are as isolated as they are in a real microVM, and every event is put through
JSON as it would be on the wire. The backend under test is the real app with
`AGENTCORE_RUNTIME_ARN` set. Its relay's only seam, `agentcore_relay._invoke`,
is replaced.

What matters: the result survives the round trip, the account is billed once
(not zero times, not twice), steps are captured on the backend, model failures
keep their 502, and the cache API carries the caches without loosening the
"estimated data is never cached" rule.
"""
import asyncio, contextvars, json, os, pathlib, sys, tempfile, types, typing

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_tmp = tempfile.TemporaryDirectory()
os.environ["AUTH_DB_PATH"] = str(pathlib.Path(_tmp.name) / "auth.db")
os.environ["AUTH_ENABLED"] = "true"
os.environ.setdefault("OPENAI_API_KEY", "sk-test-not-a-real-key")
os.environ["COMPETITOR_PROVIDER"] = "llm"          # offline: never the live scout
os.environ["LLM_RETRY_BASE_DELAY"] = "0.01"
os.environ["LLM_RETRY_MAX_DELAY"] = "0.02"
os.environ["AGENTCORE_RUNTIME_ARN"] = "arn:aws:bedrock-agentcore:us-east-1:000000000000:runtime/test"
os.environ["CACHE_API_URL"] = "http://backend"
os.environ["CACHE_API_KEY"] = "ck-test"

import httpx
from openai import APIConnectionError
from pydantic import BaseModel

import agents.llm_client as lc

import accounts
import agentcore_app
import agentcore_relay
import providers.http as phttp
from providers import benchmark_cache, cache
from models.schemas import CompetitorListing, CompetitorScoutResult
from quota import get_usage_today
from store import connect

# ── Model stub, as in smoke_resilience.py (which runs its suite on import) ──
def sample(model: type[BaseModel], depth=0):
    """Build a plausible instance of any response model from its annotations."""
    vals = {}
    for name, f in model.model_fields.items():
        ann = f.annotation
        origin = typing.get_origin(ann)
        if origin is list:
            (inner,) = typing.get_args(ann)
            if isinstance(inner, type) and issubclass(inner, BaseModel):
                vals[name] = [sample(inner, depth + 1)] if depth < 2 else []
            else:
                vals[name] = [inner("x") if inner is str else inner(1)]
        elif isinstance(ann, type) and issubclass(ann, BaseModel):
            vals[name] = sample(ann, depth + 1)
        elif ann is bool:
            vals[name] = True
        elif ann is int:
            # Deliberately out of range where a range exists, to prove clamping.
            vals[name] = 250 if name == "percentile" else 3
        elif ann is float:
            vals[name] = 99.0            # every float field is over its max
        else:
            vals[name] = f"{name}-value"
    return model(**vals)


class FakeMessage:
    def __init__(self, parsed): self.parsed, self.refusal = parsed, None
class FakeChoice:
    def __init__(self, parsed): self.message = FakeMessage(parsed)
class FakeUsage:
    prompt_tokens, completion_tokens = 1234, 567
class FakeCompletion:
    def __init__(self, parsed): self.choices, self.usage = [FakeChoice(parsed)], FakeUsage()


CALLS = []

def install_fake(fail_times=0, exc=None):
    """Patch the client so parse() fails `fail_times` then returns a sample."""
    state = {"n": 0}
    async def parse(*, model, messages, response_format, **kw):
        CALLS.append(response_format.__name__)
        state["n"] += 1
        if state["n"] <= fail_times:
            raise exc
        return FakeCompletion(sample(response_format))
    client = types.SimpleNamespace(
        chat=types.SimpleNamespace(completions=types.SimpleNamespace(parse=parse))
    )
    lc._client = client
    lc.get_openai_client = lambda: client
    return state


results = []
def check(label, passed, detail=""):
    results.append(bool(passed))
    print(f"  {'ok  ' if passed else 'FAIL'} {label}{'  ' + str(detail) if detail else ''}")


INVOKED = []

def queue_from(events_coro_factory, payload, session_id):
    """A queue fed by an async generator in its own context, as `_start` returns."""
    INVOKED.append((payload, session_id))
    queue: asyncio.Queue = asyncio.Queue()

    async def feed():
        try:
            async for event in events_coro_factory(json.loads(json.dumps(payload))):
                await queue.put(json.loads(json.dumps(event)))
        finally:
            await queue.put(agentcore_relay._DONE)

    asyncio.get_running_loop().create_task(feed(), context=contextvars.Context())
    return queue


def fake_start(payload, session_id):
    """The Runtime, in-process: own context, JSON on the wire."""
    return queue_from(agentcore_app.invoke, payload, session_id)

agentcore_relay._start = fake_start


LISTING = {"listing_input": {"product_title": "MyBrand Magnesium Glycinate 400mg",
                             "brand_name": "MyBrand", "bullet_points": ["Supports sleep"]},
           "session_id": "s1"}
PER_CALL = FakeUsage.prompt_tokens + FakeUsage.completion_tokens


def sse_events(text: str) -> list[tuple[str, str]]:
    out, name = [], None
    for line in text.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            out.append((name, line.split(":", 1)[1].strip()))
    return out


async def main():
    from main import app
    phttp.DEFAULT_BASE_DELAY = phttp.DEFAULT_MAX_DELAY = 0.0
    t = httpx.ASGITransport(app=app)
    # The Runtime's cache API calls reach this same backend app.
    phttp.make_client = lambda timeout=30.0: httpx.AsyncClient(
        timeout=timeout, transport=t, base_url="http://backend")

    async with httpx.AsyncClient(transport=t, base_url="http://backend", timeout=60) as c:
        user = await accounts.create_account("u@x.com", "supersecret123")
        r = await c.post("/api/auth/login", json={"email": "u@x.com", "password": "supersecret123"})
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"

        print("\nstreamed pipeline, run in the Runtime")
        install_fake()
        CALLS.clear()
        r = await c.post("/api/pipeline/stream", json=LISTING)
        events = sse_events(r.text)
        nodes = [json.loads(d)["node"] for n, d in events if n == "node_complete"]
        check("the run went to the Runtime", INVOKED and INVOKED[-1][0]["action"] == "pipeline")
        check("every node reached the browser", len(nodes) == 10, nodes)
        results_ev = [d for n, d in events if n == "result"]
        check("a result event arrived", len(results_ev) == 1,
              [d[:200] for n, d in events if n == "error"])
        if results_ev:
            body = json.loads(results_ev[0])
            check("it carries scores and rewrites",
                  "overall_score" in body["scores"] and body["rewrites"])
            check("the trace shows every node completed",
                  body["agent_trace"]["nodes_executed"] == 10, body["agent_trace"]["nodes_executed"])
        usage = await get_usage_today(user.account_id)
        check("billed once, for exactly the Runtime's calls",
              usage["tokens"] == len(CALLS) * PER_CALL, (usage["tokens"], len(CALLS) * PER_CALL))
        db = await connect()
        try:
            cur = await db.execute("SELECT COUNT(*) FROM tuning_steps")
            (steps,) = await cur.fetchone()
        finally:
            await db.close()
        check("each step was captured on the backend", steps == 10, steps)

        print("\nnon-streaming route, same relay")
        r = await c.post("/api/pipeline", json=LISTING)
        check("200 with a full response", r.status_code == 200 and "scores" in r.json(),
              r.status_code)

        print("\na model failure in the Runtime")
        err = APIConnectionError(request=httpx.Request("POST", "https://api.openai.com/v1"))
        install_fake(fail_times=999, exc=err)
        r = await c.post("/api/pipeline/stream", json=LISTING)
        errors = [json.loads(d) for n, d in sse_events(r.text) if n == "error"]
        check("arrives as the same upstream-model error",
              errors and errors[0]["detail"].startswith("Upstream model call failed at"),
              errors)
        r = await c.post("/api/pipeline", json=LISTING)
        check("and the non-streaming route answers 502", r.status_code == 502, r.status_code)

        print("\n/api/extract in the Runtime")
        async def canned_events(payload):
            yield {"type": "result",
                   "listing": {"product_title": "Read From Page", "brand_name": "B"},
                   "source": {"url": payload["url"], "status": "extracted"}}
            yield {"type": "usage", "calls": [
                {"caller": "extract", "model": "m", "prompt_tokens": 100,
                 "completion_tokens": 20, "duration_s": 0.1, "attempts": 1}]}
        agentcore_relay._start = lambda p, sid: queue_from(canned_events, p, sid)
        before = (await get_usage_today(user.account_id))["tokens"]
        r = await c.post("/api/extract", json={"url": "https://shop.example/p/1"})
        check("the page as read in the Runtime comes back",
              r.status_code == 200 and r.json()["listing"]["product_title"] == "Read From Page",
              r.text[:200])
        after = (await get_usage_today(user.account_id))["tokens"]
        check("its usage is billed even though it follows the result", after - before == 120,
              after - before)
        agentcore_relay._start = fake_start

        print("\na client that leaves mid-run is still billed")
        async def slow_events(payload):
            yield {"type": "node", "node": "input_parser", "output": {},
                   "duration_ms": 1, "tokens": 0}
            await asyncio.sleep(0.05)              # the run carries on in AWS
            yield {"type": "usage", "calls": [
                {"caller": "x", "model": "m", "prompt_tokens": 70,
                 "completion_tokens": 7, "duration_s": 0.1, "attempts": 1}]}
        agentcore_relay._start = lambda p, sid: queue_from(slow_events, p, sid)

        billed = []
        async def on_usage(calls):
            billed.append(sum(c.prompt_tokens + c.completion_tokens for c in calls))

        gen = agentcore_relay.run({"action": "pipeline"}, "s", on_abandoned_usage=on_usage)
        await gen.__anext__()                      # one node, then the browser closes
        await gen.aclose()
        await asyncio.sleep(0.2)
        check("closed after the first node: its usage is billed", billed == [77], billed)

        billed.clear()
        async def consume():
            async for _ in agentcore_relay.run({"action": "pipeline"}, "s",
                                               on_abandoned_usage=on_usage):
                pass
        task = asyncio.create_task(consume())
        await asyncio.sleep(0.01)                  # waiting on the Runtime
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.sleep(0.2)
        check("cancelled while waiting: its usage is billed", billed == [77], billed)

        billed.clear()
        async for _ in agentcore_relay.run({"action": "pipeline"}, "s",
                                           on_abandoned_usage=on_usage):
            pass
        check("a run read to the end is not billed twice by this path", billed == [], billed)

        print("\na stream cut off mid-run")
        async def cut_events(payload):
            yield {"type": "node", "node": "input_parser", "output": {},
                   "duration_ms": 1, "tokens": 0}
        agentcore_relay._start = lambda p, sid: queue_from(cut_events, p, sid)
        try:
            async for _ in agentcore_relay.run({"action": "pipeline"}, "s"):
                pass
            cut = None
        except RuntimeError as e:
            cut = str(e)
        check("is an error, not a partial result", cut is not None and "ended before" in cut, cut)
        agentcore_relay._start = fake_start

        print("\nreading the Runtime's stream")
        class Raw:      # arrives in pieces that split events mid-line
            def __init__(self, parts): self.parts = list(parts)
            def read1(self, n): return self.parts.pop(0) if self.parts else b""
        class Body:
            def __init__(self, parts): self._raw_stream = Raw(parts)
        got = list(agentcore_relay._lines(Body([b'data: {"a"', b': 1}\n\ndata: {"b": 2}\n', b"\n", b"data: tail"])))
        check("lines rejoin across pieces; the last one without a newline is kept",
              got == [b'data: {"a": 1}', b"", b'data: {"b": 2}', b"", b"data: tail"], got)

        print("\nthe Runtime reports busy while a run is in progress")
        install_fake()
        seen = []
        async def watch(payload):
            async for event in agentcore_app.invoke(payload):
                seen.append(agentcore_app.app.get_current_ping_status().value)
                yield event
        agentcore_relay._start = lambda p, sid: queue_from(watch, p, sid)
        async for _ in agentcore_relay.run({"action": "pipeline", **LISTING}, "s"):
            pass
        check("busy during the nodes", seen[0] == "HealthyBusy", seen[:2])
        check("healthy again once it ends", agentcore_app.app.get_current_ping_status().value == "Healthy")
        agentcore_relay._start = fake_start

        print("\ncache API")
        live = CompetitorScoutResult(
            listings=[CompetitorListing(title="Rival A", url="https://a.example/p")],
            platform="amazon", data_source="web_search")
        r = await c.post("/internal/cache/competitor/read", json={"key": "x"})
        check("no key: the route does not exist", r.status_code == 404, r.status_code)
        r = await c.post("/internal/cache/competitor/read", json={"key": "x"},
                         headers={"X-Cache-Key": "wrong"})
        check("wrong key: the route does not exist", r.status_code == 404, r.status_code)

        await cache.put("amazon", "Magnesium Glycinate", live, "spec1")
        got = await cache.get("amazon", "Magnesium Glycinate", "spec1")
        check("a live result round-trips through the API",
              got is not None and got.listings[0].title == "Rival A")
        db = await connect()
        try:
            cur = await db.execute("SELECT COUNT(*) FROM competitor_cache")
            (n,) = await cur.fetchone()
        finally:
            await db.close()
        check("and lands in the backend's own database", n >= 1, n)

        estimated = live.model_copy(update={"data_source": "llm_knowledge"})
        r = await c.post("/internal/cache/competitor/write", headers={"X-Cache-Key": "ck-test"},
                         json={"key": "est", "platform": "amazon", "subcategory": "s",
                               "payload": estimated.model_dump_json()})
        check("the route itself refuses estimated data", r.status_code == 422, r.status_code)
        r = await c.post("/internal/cache/benchmark/write", headers={"X-Cache-Key": "ck-test"},
                         json={"key": "b", "platform": "amazon", "subcategory": "s",
                               "payload": "{not json"})
        check("an unreadable payload is refused, not stored", r.status_code == 422, r.status_code)

        def down(request):
            return httpx.Response(503)
        phttp.make_client = lambda timeout=30.0: httpx.AsyncClient(
            timeout=timeout, transport=httpx.MockTransport(down))
        got = await cache.get("amazon", "Magnesium Glycinate", "spec1")
        check("an unreachable cache is a miss, not a failed run", got is None)
        rubric_miss = await benchmark_cache.read("nope")
        check("benchmark local read of a missing key is None", rubric_miss is None)

    print(f"\n{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


asyncio.run(main())
