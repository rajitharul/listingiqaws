"""
Offline tests for agent tuning, phase 1: run capture, step input rebuild,
review routes, feedback, golden cases and retention purge.

Runs the real LangGraph pipeline with a stubbed model and a temporary database.
"""
import asyncio, os, pathlib, sys, tempfile, types, typing
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_tmp = tempfile.TemporaryDirectory()
os.environ["AUTH_DB_PATH"] = str(pathlib.Path(_tmp.name) / "auth.db")
os.environ["AUTH_ENABLED"] = "true"
os.environ.setdefault("OPENAI_API_KEY", "sk-test-not-a-real-key")
# Offline: the stubbed model plays the competitor provider, never the live scout.
os.environ["COMPETITOR_PROVIDER"] = "llm"

import httpx
from pydantic import BaseModel

import accounts
import agents.llm_client as lc
from models.schemas import ListingInput
from store import connect
from tuning import capture
from tuning.registry import STEPS

results = []
def check(label, passed, detail=""):
    results.append(passed)
    print(f"  {'ok  ' if passed else 'FAIL'} {label}{'  ' + str(detail) if detail else ''}")


# ── Stubbed model (same approach as smoke_resilience.py) ─────────
def sample(model: type[BaseModel], depth=0):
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
            vals[name] = 3
        elif ann is float:
            vals[name] = 5.0
        else:
            vals[name] = f"{name}-value"
    return model(**vals)


def install_fake():
    class Usage: prompt_tokens, completion_tokens = 100, 50
    async def parse(*, model, messages, response_format, **kw):
        msg = types.SimpleNamespace(parsed=sample(response_format), refusal=None)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)], usage=Usage())
    client = types.SimpleNamespace(
        chat=types.SimpleNamespace(completions=types.SimpleNamespace(parse=parse)))
    lc._client = client
    lc.get_openai_client = lambda: client


LISTING = ListingInput(
    product_title="Magnesium 500mg 120 Capsules",
    product_description="Magnesium supplement capsules.",
    bullet_points=["500mg per capsule", "Easy to swallow"],
    brand_name="HealthPlus", platform="amazon",
)


async def login(client, email, password):
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text


async def main():
    install_fake()
    from agents.orchestrator import run_full_pipeline

    # ── Capture ──────────────────────────────────────────────────
    lc.start_usage_tracking()
    cap = await capture.start_run("sess-1", "acct_test", LISTING)
    await run_full_pipeline(LISTING, session_id="sess-1")
    db = await connect()
    cur = await db.execute("SELECT node, seq, unit, tokens FROM tuning_steps WHERE run_id = ? "
                           "ORDER BY seq", (cap.run_id,))
    steps = await cur.fetchall()
    cur = await db.execute("SELECT subcategory FROM tuning_runs WHERE run_id = ?", (cap.run_id,))
    subcategory = (await cur.fetchone())[0]
    await db.close()
    check("one step captured per node, in order",
          [s[0] for s in steps] == list(STEPS), [s[0] for s in steps])
    check("scoring steps share the 'scoring' unit",
          {s[2] for s in steps if s[0] in ("competitor_scorer", "benchmark_scorer",
                                           "rewrite_verifier")} == {"scoring"})
    check("tokens are attributed to the step that spent them",
          all(s[3] > 0 for s in steps if s[0] == "input_parser"))
    check("run picks up its subcategory from the classifier", subcategory != "", subcategory)

    # ── Rebuilding a step's input ────────────────────────────────
    seq = {s[0]: s[1] for s in steps}
    state = await capture.step_input(cap.run_id, seq["benchmark_scorer"])
    check("rebuilt input has everything the step reads",
          all(k in state for k in STEPS["benchmark_scorer"].reads))
    check("rebuilt input does not include the step's own output", "scores" not in state)
    check("rebuilt values are typed models again",
          type(state["listing_input"]).__name__ == "ListingInput"
          and state["listing_input"].product_title == LISTING.product_title)

    # ── A capture failure never breaks a run ─────────────────────
    real = capture._record_step
    async def broken(*a, **k): raise RuntimeError("disk full")
    capture._record_step = broken
    lc.start_usage_tracking()
    await capture.start_run("sess-2", "acct_test", LISTING)
    try:
        resp = await run_full_pipeline(LISTING, session_id="sess-2")
        check("pipeline completes when step capture fails", resp.scores is not None)
    except Exception as e:
        check("pipeline completes when step capture fails", False, e)
    capture._record_step = real

    # ── Review routes and roles ──────────────────────────────────
    await accounts.create_account("admin@x.com", "supersecret123", role="admin")
    await accounts.create_account("rev@x.com", "reviewpass123", role="reviewer")
    await accounts.create_account("mem@x.com", "memberpass123", role="member")

    from main import app
    t = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=t, base_url="http://t") as rev, \
               httpx.AsyncClient(transport=t, base_url="http://t") as mem, \
               httpx.AsyncClient(transport=t, base_url="http://t") as adm:
        await login(rev, "rev@x.com", "reviewpass123")
        await login(mem, "mem@x.com", "memberpass123")
        await login(adm, "admin@x.com", "supersecret123")

        r = await mem.get("/api/review/queue")
        check("member cannot open the review queue", r.status_code == 403, r.status_code)

        r = await rev.get("/api/review/queue?limit=5")
        q = r.json()
        check("reviewer gets a queue", r.status_code == 200 and len(q) == 5, len(q))
        check("queue mixes agents rather than one agent's backlog",
              len({i["unit"] for i in q}) == 5, [i["unit"] for i in q])

        r = await rev.get("/api/review/runs?q=Magnesium")
        check("runs are searchable", r.status_code == 200 and any(
            x["run_id"] == cap.run_id for x in r.json()))

        r = await rev.get(f"/api/review/runs/{cap.run_id}")
        check("run detail lists its steps", r.status_code == 200 and len(r.json()["steps"]) == 10)

        step_id = next(s["step_id"] for s in r.json()["steps"]
                       if s["node"] == "recommendation_engine")
        r = await rev.get(f"/api/review/steps/{step_id}")
        body = r.json()
        check("step shows exactly the inputs the agent reads",
              set(body["input"]) == set(STEPS["recommendation_engine"].reads), sorted(body["input"]))
        check("step shows what the agent returned", "recommendations" in body["output"])

        r = await rev.post(f"/api/review/steps/{step_id}/feedback",
                           json={"verdict": "bad", "comment": ""})
        check("negative verdict without a comment -> 400", r.status_code == 400, r.status_code)
        r = await rev.post(f"/api/review/steps/{step_id}/feedback",
                           json={"verdict": "meh", "comment": "x"})
        check("unknown verdict -> 400", r.status_code == 400, r.status_code)
        r = await rev.post(f"/api/review/steps/{step_id}/feedback", json={
            "verdict": "bad", "comment": "Recommends adding a claim the product cannot make.",
            "correction": "Drop the 'clinically proven' suggestion."})
        check("reviewer submits feedback", r.status_code == 201, r.status_code)
        r = await rev.get(f"/api/review/steps/{step_id}")
        fb = r.json()["feedback"]
        check("feedback is shown on the step with its author",
              len(fb) == 1 and fb[0]["author"] == "rev@x.com" and fb[0]["status"] == "open")
        r = await rev.get("/api/review/queue?limit=100")
        check("reviewed step leaves the queue", all(i["step_id"] != step_id for i in r.json()))

        r = await rev.post("/api/review/steps/step_nope/feedback",
                           json={"verdict": "good"})
        check("feedback on unknown step -> 404", r.status_code == 404, r.status_code)

        golden_id = next(s["step_id"] for s in (await rev.get(
            f"/api/review/runs/{cap.run_id}")).json()["steps"] if s["node"] == "input_parser")
        r = await rev.put(f"/api/admin/golden/{golden_id}")
        check("reviewer cannot mark golden", r.status_code == 403, r.status_code)
        r = await adm.put(f"/api/admin/golden/{golden_id}")
        check("admin marks a step golden", r.status_code == 200, r.status_code)
        r = await adm.get(f"/api/review/steps/{golden_id}")
        check("golden flag shows on the step", r.json()["golden"] is True)

    # ── Retention purge ──────────────────────────────────────────
    lc.start_usage_tracking()
    old = await capture.start_run("sess-old", "acct_test", LISTING)
    await run_full_pipeline(LISTING, session_id="sess-old")
    long_ago = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
    db = await connect()
    await db.execute("UPDATE tuning_runs SET created_at = ?", (long_ago,))
    await db.commit()
    await db.close()
    deleted = await capture.purge(90)
    db = await connect()
    cur = await db.execute("SELECT run_id FROM tuning_runs")
    left = {r[0] for r in await cur.fetchall()}
    cur = await db.execute("SELECT COUNT(*) FROM tuning_steps WHERE run_id = ?", (old.run_id,))
    old_steps = (await cur.fetchone())[0]
    await db.close()
    check("old run without feedback is purged with its steps",
          old.run_id not in left and old_steps == 0, deleted)
    check("old run with feedback or a golden step is kept", cap.run_id in left)

    print()
    print(f"{sum(results)}/{len(results)} checks passed")
    print("TUNING REVIEW PASS" if all(results) else "TUNING REVIEW FAIL")
    return 0 if all(results) else 1


sys.exit(asyncio.run(main()))
