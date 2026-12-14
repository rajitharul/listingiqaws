"""
The agent work, as an AgentCore Runtime agent.

This runs in AWS, not on the backend server. The backend (`agentcore_relay.py`)
invokes it and keeps everything that is not agent work: login, quotas, billing,
run capture, score history and the SSE stream to the browser. It deliberately
does not import `main.py`.

Payload: {"action": "pipeline", "session_id", "listing_input"}
      or {"action": "extract", "url", "listing"}

Events, each one streamed as an SSE `data:` frame:
  {"type": "node", "node", "output", "duration_ms", "tokens"}   pipeline, per node
  {"type": "result", "listing", "source"}                       extract
  {"type": "usage", "calls": [...]}                             always, before any error
  {"type": "error", "kind": "llm"|"other", "detail", "caller", "attempts"}

Usage is sent even when the run fails: failed runs are billed too, and the
ledger lives here now, not in the backend process.

Build with Dockerfile.agentcore; see docs/AGENTCORE.md.
"""
import logging
import time
from dataclasses import asdict

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from opentelemetry import trace

from agents.llm_client import LLMCallError, RunUsage, start_usage_tracking
from agents.orchestrator import get_compiled_graph
from models.schemas import ListingInput
from providers.extract.listing import extract_listing
from tuning.capture import dump_state

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s │ %(levelname)-5s │ %(name)-35s │ %(message)s")
log = logging.getLogger("listingiq.agentcore")

app = BedrockAgentCoreApp()
# One span per pipeline stage, for AgentCore Observability. A no-op unless the
# process runs under opentelemetry-instrument (Dockerfile.agentcore).
tracer = trace.get_tracer("listingiq.pipeline")


@app.entrypoint
async def invoke(payload: dict):
    ledger = start_usage_tracking()
    error = None
    # While a run is in progress /ping must say HealthyBusy, or AgentCore treats
    # the session as idle and stops it mid-stream after the idle timeout.
    task_id = app.add_async_task(payload.get("action") or "pipeline")
    try:
        if payload.get("action") == "extract":
            existing = payload.get("listing")
            listing, source = await extract_listing(
                payload["url"], existing=ListingInput(**existing) if existing else None)
            yield {"type": "result", "listing": listing.model_dump(mode="json"),
                   "source": source.model_dump(mode="json")}
        else:
            async for event in _pipeline(payload, ledger):
                yield event
    except Exception as e:                                   # noqa: BLE001
        log.error("Run failed: %s", e, exc_info=True)
        error = e
    finally:
        app.complete_async_task(task_id)

    yield {"type": "usage", "calls": [asdict(c) for c in ledger.calls]}
    if error is not None:
        yield _error_event(error)


async def _pipeline(payload: dict, ledger: RunUsage):
    session_id = payload.get("session_id") or "default"
    initial_state = {
        "listing_input": ListingInput(**payload["listing_input"]),
        "session_id": session_id,
        "account_id": payload.get("account_id", ""),
    }
    config = {"configurable": {"thread_id": session_id + "_stream"}}
    t0, tokens0 = time.time_ns(), 0
    async for event in get_compiled_graph().astream(
        initial_state, config=config, stream_mode="updates"
    ):
        for node, output in event.items():
            now = time.time_ns()
            if node != "__start__":
                tokens = ledger.total_tokens - tokens0
                # The graph is sequential, so a stage spans exactly from the end
                # of the previous one to its own update.
                tracer.start_span(f"stage {node}", start_time=t0, attributes={
                    "listingiq.stage": node, "listingiq.tokens": tokens,
                    "session.id": session_id,
                }).end(end_time=now)
                yield {"type": "node", "node": node, "output": dump_state(output),
                       "duration_ms": round((now - t0) / 1e6, 1), "tokens": tokens}
            t0, tokens0 = now, ledger.total_tokens


def _error_event(e: Exception) -> dict:
    if isinstance(e, LLMCallError):
        return {"type": "error", "kind": "llm", "detail": str(e),
                "caller": e.caller, "attempts": e.attempts}
    return {"type": "error", "kind": "other", "detail": str(e)}


if __name__ == "__main__":
    app.run()   # 0.0.0.0:8080 — /invocations and /ping, as AgentCore requires
