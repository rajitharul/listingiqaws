"""
Brand memory: guidelines and feedback per brand, in-process or in AgentCore
Memory, and the writing agents actually told to follow them.

Offline: the AgentCore Memory client is a fake that records each call, so the
calls themselves (actor, session, namespace) are what is checked.
"""
import asyncio, os, pathlib, re, sys, tempfile, types

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_tmp = tempfile.TemporaryDirectory()
os.environ["AUTH_DB_PATH"] = str(pathlib.Path(_tmp.name) / "auth.db")
os.environ.setdefault("OPENAI_API_KEY", "sk-test")

import agents.feedback_memory as fm
from models.schemas import FeedbackEntry

results = []
def check(label, passed, detail=""):
    results.append(passed)
    print(f"  {'ok  ' if passed else 'FAIL'} {label}{'  ' + str(detail) if detail else ''}")

# AgentCore's own pattern for an actor id (from the service model).
ACTOR_PATTERN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9-_/]*(?::[a-zA-Z0-9-_/]+)*[a-zA-Z0-9-_/]*")
STATE = {"account_id": "acct_a1", "parsed_listing": {
    "brand_name": "Glow & Co.", "original_title": "Vitamin C Serum 20%"}}


from models.schemas import (CompetitorAnalysis, DimensionScore, ExtractedEntities,
                            ListingScore, ParsedListing, RubricDimension, ScoringRubric)
ANALYSIS = CompetitorAnalysis(keyword_patterns=[], claim_patterns=[], trust_signals=[],
                              structural_patterns={"listings_counted": 8}, summary="s")
SCORES = ListingScore(overall_score=3.2, dimension_scores=[DimensionScore(
    dimension="D", weight=1.0, score=0.0, explanation="e", competitor_avg=6.0, gap=6.0)])
PARSED = ParsedListing(original_title="t", original_description="d", brand_name="b",
                       platform="amazon", extracted_entities=ExtractedEntities())
RUBRIC = ScoringRubric(subcategory="X", version="1.0", dimensions=[
    RubricDimension(name="D", weight=1.0, description="d", scoring_criteria="c")])


def stub_model():
    """The model client, replaced: records the prompt, returns no recommendations."""
    from models.llm_responses import RecommendationResultOut
    import agents.llm_client as lc
    seen = {}
    async def parse(**kw):
        seen["prompt"] = kw["messages"][0]["content"]
        msg = types.SimpleNamespace(parsed=RecommendationResultOut(
            recommendations=[], quick_wins=[], strategic_moves=[]), refusal=None)
        return types.SimpleNamespace(
            choices=[types.SimpleNamespace(message=msg)],
            usage=types.SimpleNamespace(prompt_tokens=10, completion_tokens=5))
    client = types.SimpleNamespace(
        chat=types.SimpleNamespace(completions=types.SimpleNamespace(parse=parse)))
    lc._client = client
    lc.get_openai_client = lambda: client
    return seen


class FakeMemory:
    """bedrock-agentcore data plane: events per (actor, session), records per namespace."""
    def __init__(self, fail=False):
        self.calls, self.events, self.records, self.fail = [], {}, {}, fail

    def _log(self, op, kw):
        self.calls.append((op, kw))
        if self.fail:
            raise RuntimeError("AccessDeniedException")

    def create_event(self, **kw):
        self._log("create_event", kw)
        self.events.setdefault((kw["actorId"], kw["sessionId"]), []).append(
            {"payload": kw["payload"]})
        return {"event": {}}

    def list_events(self, **kw):
        self._log("list_events", kw)
        return {"events": self.events.get((kw["actorId"], kw["sessionId"]), [])}

    def retrieve_memory_records(self, **kw):
        self._log("retrieve_memory_records", kw)
        return {"memoryRecordSummaries": [{"content": {"text": t}}
                                          for t in self.records.get(kw["namespace"], [])]}

    def list_memory_records(self, **kw):
        self._log("list_memory_records", kw)
        return self.retrieve_memory_records(**kw)


async def main():
    print("\nactors")
    a = fm.actor_id("acct_a1", "Glow & Co.")
    check("one brand of one account", a == "acct_a1/glow-co", a)
    check("a valid AgentCore actor id, even from odd input",
          all(ACTOR_PATTERN.fullmatch(fm.actor_id(acc, b)) for acc, b in
              [("acct_a1", "Glow & Co."), ("", ""), ("x y", "!!!"), ("acct_1", "ÜBER Nährstoff")]))

    print("\nin-process (no AGENTCORE_MEMORY_ARN)")
    fm.AGENTCORE_MEMORY_ARN = ""
    await fm.add_guideline("acct_a1", "Glow & Co.", "Never use the word cheap")
    mine = await fm.get_memory_context("acct_a1", "glow & co.")
    check("a guideline is kept under its brand", [m.guideline for m in mine] == ["Never use the word cheap"])
    check("another account with the same brand name sees none of it",
          await fm.get_memory_context("acct_b2", "Glow & Co.") == [])
    g = await fm.guidance_for(STATE)
    check("the agents are given it", "Never use the word cheap" in g and g.startswith("BRAND MEMORY"), g)
    check("no account, no memory", await fm.guidance_for({**STATE, "account_id": ""}) == "")
    check("no brand, no memory",
          await fm.guidance_for({**STATE, "parsed_listing": {"brand_name": ""}}) == "")

    print("\nAgentCore Memory")
    fake = FakeMemory()
    fm._client = fake
    fm.AGENTCORE_MEMORY_ARN = "arn:aws:bedrock-agentcore:ap-south-1:000000000000:memory/listingiq_mem-AbC123"
    await fm.add_guideline("acct_a1", "Glow & Co.", "Say affordable, not cheap")
    op, kw = fake.calls[-1]
    check("a guideline is an event in the actor's guidelines session",
          op == "create_event" and kw["memoryId"] == "listingiq_mem-AbC123"
          and kw["actorId"] == "acct_a1/glow-co" and kw["sessionId"] == "guidelines"
          and kw["payload"][0]["conversational"]["content"]["text"] == "Say affordable, not cheap", kw)

    await fm.record_feedback("acct_a1", FeedbackEntry(
        session_id="s", brand_name="Glow & Co.", feedback_type="rejected",
        original_content="o", suggested_content="Clinically proven", user_comment="we have no trial"))
    op, kw = fake.calls[-1]
    check("rejected feedback is an event in the feedback session",
          op == "create_event" and kw["sessionId"] == "feedback"
          and "we have no trial" in kw["payload"][0]["conversational"]["content"]["text"])
    n = len(fake.calls)
    await fm.record_feedback("acct_a1", FeedbackEntry(
        session_id="s", brand_name="Glow & Co.", feedback_type="rejected",
        original_content="o", suggested_content="x"))
    check("feedback that teaches nothing writes nothing", len(fake.calls) == n)

    fake.records["/brands/acct_a1/glow-co/"] = ["Prefers no medical claims"]
    ctx = await fm.get_memory_context("acct_a1", "Glow & Co.")
    check("the panel shows guidelines verbatim and learned preferences",
          [(m.source, m.guideline) for m in ctx] ==
          [("brand_guideline", "Say affordable, not cheap"),
           ("learned_preference", "Prefers no medical claims")], ctx)

    g = await fm.guidance_for(STATE)
    retrieve = [kw for op, kw in fake.calls if op == "retrieve_memory_records"][-1]
    check("learned preferences are searched in the brand's namespace, by this listing",
          retrieve["namespace"] == "/brands/acct_a1/glow-co/"
          and retrieve["searchCriteria"]["searchQuery"] == "Vitamin C Serum 20%", retrieve)
    check("both reach the agents",
          "Say affordable, not cheap" in g and "(learned) Prefers no medical claims" in g, g)

    fm._client = FakeMemory(fail=True)
    check("memory down: the agents write without it, the run goes on",
          await fm.guidance_for(STATE) == "")

    print("\nthe writing agents")
    from agents.recommendation_engine import generate_recommendations
    seen = stub_model()
    await generate_recommendations(SCORES, ANALYSIS, PARSED, RUBRIC, "BRAND MEMORY — x:\n  - Never say cheap")
    check("recommendations are told the brand's rules",
          "Never say cheap" in seen["prompt"] and "Never recommend anything these rule out" in seen["prompt"])
    await generate_recommendations(SCORES, ANALYSIS, PARSED, RUBRIC)
    check("and without memory the prompt is unchanged", "BRAND MEMORY" not in seen["prompt"])


asyncio.run(main())
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
