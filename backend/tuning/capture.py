"""
Recording every pipeline run step by step, for reviewers.

`start_run()` stores the run's input once and puts a capture handle in a
contextvar. `wrap()` decorates each graph node: after the node returns, its
output is stored as one step. A step's input is never stored; `step_input()`
rebuilds it from the run input plus the outputs of earlier steps.

Capture must never break a customer's run: every write is guarded and only
logged on failure.
"""
from __future__ import annotations

import contextvars
import json
import logging
import time
import typing
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from pydantic import TypeAdapter

from agents.graph_state import ListingIQState
from agents.llm_client import get_usage
from store import connect
from tuning.registry import STEPS

log = logging.getLogger("listingiq.tuning")

_HINTS = typing.get_type_hints(ListingIQState)
_ADAPTERS = {k: TypeAdapter(t) for k, t in _HINTS.items()}


@dataclass
class RunCapture:
    run_id: str
    seq: int = 0


_current: contextvars.ContextVar[RunCapture | None] = contextvars.ContextVar(
    "listingiq_capture", default=None)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def dump_state(part: dict) -> dict:
    """State values (Pydantic models) -> plain JSON-able values."""
    return {k: (_ADAPTERS[k].dump_python(v, mode="json") if k in _ADAPTERS else v)
            for k, v in part.items()}


def load_state(part: dict) -> dict:
    """The inverse of dump_state: plain values -> the typed state values."""
    return {k: (_ADAPTERS[k].validate_python(v) if k in _ADAPTERS else v)
            for k, v in part.items()}


async def start_run(session_id: str, account_id: str, listing_input) -> RunCapture | None:
    """Store the run input and start capturing this task's graph steps."""
    try:
        li = listing_input
        cap = RunCapture(run_id=f"run_{uuid.uuid4().hex[:16]}")
        db = await connect()
        try:
            await db.execute(
                "INSERT INTO tuning_runs (run_id, session_id, account_id, created_at, "
                "product_title, brand_name, platform, market, input_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (cap.run_id, session_id, account_id, _now(), li.product_title, li.brand_name,
                 li.platform, li.market,
                 json.dumps(dump_state({"listing_input": li, "session_id": session_id}))))
            await db.commit()
        finally:
            await db.close()
        _current.set(cap)
        return cap
    except Exception as ex:
        log.warning("Run capture could not start: %s", ex)
        _current.set(None)
        return None


async def _record_step(cap: RunCapture, node: str, output: dict, duration_ms: float,
                       tokens: int) -> None:
    cap.seq += 1
    db = await connect()
    try:
        await db.execute(
            "INSERT INTO tuning_steps (step_id, run_id, seq, node, unit, output_json, "
            "duration_ms, tokens, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (f"step_{uuid.uuid4().hex[:16]}", cap.run_id, cap.seq, node, STEPS[node].unit,
             json.dumps(dump_state(output)), duration_ms, tokens, _now()))
        category = output.get("category")
        if category is not None:
            await db.execute(
                "UPDATE tuning_runs SET vertical = ?, subcategory = ? WHERE run_id = ?",
                (category.vertical, category.subcategory, cap.run_id))
        await db.commit()
    finally:
        await db.close()


async def record_step(node: str, output: dict, duration_ms: float, tokens: int) -> None:
    """
    Capture a step that ran somewhere else — in AgentCore Runtime, where there
    is no database and `wrap` therefore records nothing — into the current run.
    """
    cap = _current.get()
    if cap is None:
        return
    try:
        await _record_step(cap, node, output, duration_ms, tokens)
    except Exception as ex:
        log.warning("Could not capture step %s: %s", node, ex)


def wrap(node: str, fn):
    """Wrap a graph node so its output is captured as a step of the current run."""
    async def captured(state):
        usage = get_usage()
        tokens_before = usage.total_tokens if usage else 0
        t0 = time.perf_counter()
        output = await fn(state)
        cap = _current.get()
        if cap is not None:
            try:
                tokens = (usage.total_tokens - tokens_before) if usage else 0
                await _record_step(cap, node, output,
                                   (time.perf_counter() - t0) * 1000, tokens)
            except Exception as ex:
                log.warning("Could not capture step %s: %s", node, ex)
        return output
    captured.__name__ = getattr(fn, "__name__", node)
    return captured


async def step_input(run_id: str, seq: int) -> dict:
    """The graph state as it was just before step `seq` ran (typed values)."""
    db = await connect()
    try:
        cur = await db.execute("SELECT input_json FROM tuning_runs WHERE run_id = ?", (run_id,))
        row = await cur.fetchone()
        if row is None:
            raise KeyError(run_id)
        state = json.loads(row[0])
        cur = await db.execute(
            "SELECT output_json FROM tuning_steps WHERE run_id = ? AND seq < ? ORDER BY seq",
            (run_id, seq))
        for (out,) in await cur.fetchall():
            state.update(json.loads(out))
    finally:
        await db.close()
    return load_state(state)


async def purge(retention_days: int) -> int:
    """
    Delete runs older than the retention period, unless one of their steps
    has feedback or is in the golden set. Returns the number of runs deleted.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
    keep = """
        SELECT s.run_id FROM tuning_steps s
        WHERE s.step_id IN (SELECT step_id FROM tuning_feedback)
           OR s.step_id IN (SELECT step_id FROM tuning_golden)
    """
    db = await connect()
    try:
        cur = await db.execute(
            f"SELECT run_id FROM tuning_runs WHERE created_at < ? AND run_id NOT IN ({keep})",
            (cutoff,))
        ids = [r[0] for r in await cur.fetchall()]
        for run_id in ids:
            await db.execute("DELETE FROM tuning_steps WHERE run_id = ?", (run_id,))
            await db.execute("DELETE FROM tuning_runs WHERE run_id = ?", (run_id,))
        await db.commit()
    finally:
        await db.close()
    if ids:
        log.info("Purged %d captured runs older than %d days", len(ids), retention_days)
    return len(ids)
