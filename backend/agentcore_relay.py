"""
Calling the agent work in AgentCore Runtime from the backend.

Used when `AGENTCORE_RUNTIME_ARN` is set. The Runtime side and its event
format are in `agentcore_app.py`. This module turns that stream back into what
the in-process code would have produced:

- `usage` events go into this task's ledger, so `_settle_usage` bills the
  account exactly as it does for a local run;
- an `error` event is raised as the exception the local code would have
  raised (`LLMCallError` keeps its 502 mapping);
- `node` and `result` events are yielded to the caller.

boto3 is synchronous, so the response is read on a worker thread and handed
over through a queue. The invoke is never retried: a retry would run, and pay
for, the whole pipeline again.

**A caller that leaves early does not stop the Runtime.** Locally, a browser
disconnect cancels the graph. Here the run carries on in AWS and its tokens are
spent regardless, so `on_abandoned_usage` is handed the run's usage once it
arrives, for billing. Without it, closing the tab mid-run would be free.
"""
from __future__ import annotations

import asyncio
import json
import threading
import uuid
from typing import Awaitable, Callable

import boto3
from botocore.config import Config

from agents.llm_client import CallUsage, LLMCallError, get_usage
from config import AGENTCORE_RUNTIME_ARN

_client = None
_DONE = object()


def _get_client():
    global _client
    if _client is None:
        # The region is the ARN's 4th field. boto3 ignores AWS_REGION outside
        # AWS's own compute, so relying on the environment left it unset.
        _client = boto3.client(
            "bedrock-agentcore",
            region_name=AGENTCORE_RUNTIME_ARN.split(":")[3],
            config=Config(read_timeout=600, retries={"total_max_attempts": 1}))
    return _client


def _lines(body):
    """
    The stream's lines, each as soon as it has fully arrived.

    Not `StreamingBody.iter_lines()`: it reads 1024 bytes at a time and blocks
    until it has all of them, so the end of each event waited for the next one
    to arrive, and every stage reached the browser one stage late.
    """
    raw, pending = body._raw_stream, b""
    while chunk := raw.read1(65536):        # whatever has arrived, without waiting for more
        *lines, pending = (pending + chunk).split(b"\n")
        yield from lines
    if pending:
        yield pending


def _start(payload: dict, session_id: str) -> asyncio.Queue:
    """Invoke the Runtime on a worker thread. Its events arrive on the queue, then _DONE."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def pump():
        try:
            response = _get_client().invoke_agent_runtime(
                agentRuntimeArn=AGENTCORE_RUNTIME_ARN,
                # A fresh microVM session per run; AgentCore requires >= 33 chars.
                runtimeSessionId=f"{session_id}-{uuid.uuid4().hex}",
                payload=json.dumps(payload).encode(),
            )
            for line in _lines(response["response"]):
                if line.startswith(b"data: "):
                    loop.call_soon_threadsafe(queue.put_nowait, json.loads(line[6:]))
        except Exception as e:                               # noqa: BLE001
            loop.call_soon_threadsafe(queue.put_nowait, e)
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, _DONE)

    threading.Thread(target=pump, daemon=True).start()
    return queue


def _usage_calls(event: dict) -> list[CallUsage]:
    return [CallUsage(**c) for c in event["calls"]]


async def _drain(queue: asyncio.Queue, on_usage) -> None:
    """Read what is left of an abandoned run and bill its usage."""
    calls = None
    while (item := await queue.get()) is not _DONE:
        if isinstance(item, dict) and item.get("type") == "usage":
            calls = _usage_calls(item)
    if calls:
        await on_usage(calls)


async def run(payload: dict, session_id: str,
              on_abandoned_usage: Callable[[list[CallUsage]], Awaitable[None]] | None = None):
    """Yield the Runtime's `node` and `result` events; handle usage and errors."""
    queue = _start(payload, session_id)
    usage_seen: list[CallUsage] | None = None
    try:
        while (item := await queue.get()) is not _DONE:
            if isinstance(item, Exception):
                raise RuntimeError(f"AgentCore Runtime call failed: {item}") from item
            kind = item.get("type")
            if kind == "usage":
                usage_seen = _usage_calls(item)
                ledger = get_usage()
                if ledger is not None:
                    ledger.calls.extend(usage_seen)
            elif kind == "error":
                if item.get("kind") == "llm":
                    raise LLMCallError(item["caller"], item["attempts"],
                                       RuntimeError(item["detail"]))
                raise RuntimeError(item["detail"])
            elif kind is None and "error" in item:
                # The SDK's own frame, when something fails outside our handler.
                raise RuntimeError(f"AgentCore Runtime: {item['error']}")
            else:
                yield item
        if usage_seen is None:
            # Every run sends usage before it ends, even a failed one. Without it
            # the stream was cut off: the session was stopped, not the run finished.
            raise RuntimeError("AgentCore Runtime stream ended before the run finished; "
                               "see the runtime's CloudWatch logs")
    except (asyncio.CancelledError, GeneratorExit):
        # The caller left before the end, so it will never settle this run.
        if on_abandoned_usage is not None:
            loop = asyncio.get_running_loop()
            if usage_seen is not None:
                loop.create_task(on_abandoned_usage(usage_seen))
            else:
                loop.create_task(_drain(queue, on_abandoned_usage))
        raise
