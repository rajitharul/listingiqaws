"""
Brand memory: each brand's guidelines and feedback, and what the writing agents
are told to follow.

With `AGENTCORE_MEMORY_ARN` set it lives in AgentCore Memory, so it survives
restarts and the Runtime and the backend see the same memory:

- **actor** = one brand of one account (`actor_id`), so two customers with the
  same brand name never share guidelines;
- **short-term memory**: every guideline and piece of feedback is an event, in
  the actor's `guidelines` or `feedback` session. Guidelines are read back
  verbatim, immediately, for the panel and the agents;
- **long-term memory**: the memory's user-preference strategy distils those
  events into preference records in the background (it takes a minute or so),
  stored under `NAMESPACE`. The agents search them by meaning.

Without it, an in-process store, lost on restart: local development and tests.

Memory never fails a run. If it cannot be read, the agents write without it.
"""
import asyncio
import logging
import re
import time
from datetime import datetime, timezone

from config import AGENTCORE_MEMORY_ARN
from models.schemas import FeedbackEntry, MemoryEntry

log = logging.getLogger("listingiq.memory")

GUIDELINES, FEEDBACK = "guidelines", "feedback"   # short-term sessions per actor
# Must match the namespace configured on the memory's strategy, with {actorId}.
NAMESPACE = "/brands/{actorId}/"

# -- In-process stores, used when AGENTCORE_MEMORY_ARN is not set --
_feedback_log: list[dict] = []
_memory_store: dict[str, list[MemoryEntry]] = {}  # keyed by actor_id

_client = None


def actor_id(account_id: str, brand_name: str) -> str:
    """One brand of one account. AgentCore actor ids allow [A-Za-z0-9-_/]."""
    account = re.sub(r"[^A-Za-z0-9_-]+", "-", account_id or "local").strip("-_") or "local"
    brand = re.sub(r"[^a-z0-9]+", "-", (brand_name or "").lower()).strip("-") or "unbranded"
    return f"{account}/{brand}"


def _memory():
    """(client, memory id) for AgentCore Memory; the region is the ARN's."""
    global _client
    if _client is None:
        import boto3
        _client = boto3.client("bedrock-agentcore",
                               region_name=AGENTCORE_MEMORY_ARN.split(":")[3])
    return _client, AGENTCORE_MEMORY_ARN.rsplit("/", 1)[-1]


async def _add_event(actor: str, session: str, text: str) -> None:
    client, memory_id = _memory()
    await asyncio.to_thread(
        client.create_event, memoryId=memory_id, actorId=actor, sessionId=session,
        eventTimestamp=datetime.now(timezone.utc),
        payload=[{"conversational": {"content": {"text": text}, "role": "USER"}}])


async def _list_events(actor: str, session: str) -> list[str]:
    client, memory_id = _memory()
    out = await asyncio.to_thread(
        client.list_events, memoryId=memory_id, actorId=actor, sessionId=session,
        includePayloads=True, maxResults=100)
    return [p["conversational"]["content"]["text"]
            for e in out.get("events", []) for p in e.get("payload", [])
            if "conversational" in p]


async def _records(actor: str, query: str | None = None, top_k: int = 5) -> list[str]:
    """Long-term records: searched by meaning when given a query, else listed."""
    client, memory_id = _memory()
    namespace = NAMESPACE.format(actorId=actor)
    if query:
        out = await asyncio.to_thread(
            client.retrieve_memory_records, memoryId=memory_id, namespace=namespace,
            searchCriteria={"searchQuery": query, "topK": top_k})
    else:
        out = await asyncio.to_thread(
            client.list_memory_records, memoryId=memory_id, namespace=namespace,
            maxResults=50)
    return [r["content"]["text"] for r in out.get("memoryRecordSummaries", [])
            if r.get("content", {}).get("text")]


def _feedback_text(entry: FeedbackEntry) -> tuple[str, str] | None:
    """(source, text) that a piece of feedback teaches, or None if nothing."""
    if entry.feedback_type == "rejected" and entry.user_comment:
        return ("human_feedback",
                f"User rejected: '{entry.suggested_content}'. Reason: {entry.user_comment}")
    if entry.feedback_type == "guideline":
        return "brand_guideline", entry.user_comment
    if entry.feedback_type == "accepted":
        return ("learned_preference",
                f"User approved suggestion for {entry.dimension}: '{entry.suggested_content}'")
    return None


async def record_feedback(account_id: str, entry: FeedbackEntry) -> dict:
    """Record human feedback into the memory system."""
    _feedback_log.append({
        "timestamp": time.time(),
        "session_id": entry.session_id,
        "brand_name": entry.brand_name,
        "feedback_type": entry.feedback_type,
        "original_content": entry.original_content,
        "suggested_content": entry.suggested_content,
        "user_comment": entry.user_comment,
        "dimension": entry.dimension,
    })
    taught = _feedback_text(entry)
    if taught:
        source, text = taught
        actor = actor_id(account_id, entry.brand_name)
        if AGENTCORE_MEMORY_ARN:
            await _add_event(actor, GUIDELINES if source == "brand_guideline" else FEEDBACK, text)
        else:
            _memory_store.setdefault(actor, []).append(MemoryEntry(
                brand_name=entry.brand_name, guideline=text, source=source,
                confidence={"brand_guideline": 1.0, "human_feedback": 0.9}.get(source, 0.8)))
    return {"status": "recorded", "total_feedback": len(_feedback_log)}


async def add_guideline(account_id: str, brand_name: str, guideline: str) -> MemoryEntry:
    """Directly add a brand guideline to memory."""
    entry = MemoryEntry(brand_name=brand_name, guideline=guideline,
                        source="brand_guideline", confidence=1.0)
    actor = actor_id(account_id, brand_name)
    if AGENTCORE_MEMORY_ARN:
        await _add_event(actor, GUIDELINES, guideline)
    else:
        _memory_store.setdefault(actor, []).append(entry)
    return entry


async def get_memory_context(account_id: str, brand_name: str) -> list[MemoryEntry]:
    """A brand's guidelines, and the preferences learned from its feedback."""
    actor = actor_id(account_id, brand_name)
    if not AGENTCORE_MEMORY_ARN:
        return _memory_store.get(actor, [])
    guidelines, learned = await asyncio.gather(_list_events(actor, GUIDELINES), _records(actor))
    return ([MemoryEntry(brand_name=brand_name, guideline=g, source="brand_guideline")
             for g in guidelines] +
            [MemoryEntry(brand_name=brand_name, guideline=r, source="learned_preference",
                         confidence=0.8) for r in learned])


async def guidance_for(state: dict) -> str:
    """
    The prompt block of this brand's guidelines and learned preferences, or "".

    Guidelines are the brand's own words and all of them apply. Learned
    preferences are searched by relevance to this listing.
    """
    account_id = state.get("account_id")
    parsed = state.get("parsed_listing")
    if isinstance(parsed, dict):
        brand, title = parsed.get("brand_name", ""), parsed.get("original_title", "")
    elif parsed is not None:
        brand, title = parsed.brand_name, parsed.original_title
    else:
        return ""
    if not account_id or not brand:
        return ""
    actor = actor_id(account_id, brand)
    try:
        if AGENTCORE_MEMORY_ARN:
            guidelines, learned = await asyncio.gather(
                _list_events(actor, GUIDELINES), _records(actor, query=title or brand))
        else:
            entries = _memory_store.get(actor, [])
            guidelines = [e.guideline for e in entries if e.source == "brand_guideline"]
            learned = [e.guideline for e in entries if e.source != "brand_guideline"]
    except Exception as e:                                   # noqa: BLE001
        log.warning("Brand memory unavailable for %s, writing without it: %s", actor, e)
        return ""
    lines = [f"  - {g}" for g in guidelines] + [f"  - (learned) {r}" for r in learned]
    if not lines:
        return ""
    log.info("brand memory for %s: %d guideline(s), %d learned", actor,
             len(guidelines), len(learned))
    return ("BRAND MEMORY — this brand's own guidelines and what it has taught us "
            "through feedback. Follow them; where they conflict with anything else "
            "in this prompt, they win:\n" + "\n".join(lines))


def get_feedback_log(brand_name: str | None = None) -> list[dict]:
    """Retrieve the feedback log, optionally filtered by brand."""
    if brand_name:
        return [
            f for f in _feedback_log if f["brand_name"].lower() == brand_name.lower()
        ]
    return _feedback_log
