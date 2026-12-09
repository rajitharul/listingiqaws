"""
Read and write side of the review screen: queue, runs, steps, feedback,
golden cases. All reviewer-facing; no model calls.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from store import connect
from tuning.capture import dump_state, step_input
from tuning.registry import STEPS

VERDICTS = ("good", "partly", "bad")

_RUN_COLS = ("run_id, created_at, product_title, brand_name, platform, market, "
             "vertical, subcategory")


def _run_row(r) -> dict:
    return dict(zip(_RUN_COLS.split(", "), r))


async def queue(limit: int = 20) -> list[dict]:
    """
    Steps nobody has reviewed yet, newest first, interleaved across units so
    one agent cannot fill the queue.
    """
    db = await connect()
    try:
        cur = await db.execute(f"""
            SELECT s.step_id, s.node, s.unit, s.created_at, r.product_title, r.subcategory
            FROM tuning_steps s JOIN tuning_runs r ON r.run_id = s.run_id
            WHERE s.step_id NOT IN (SELECT step_id FROM tuning_feedback)
            ORDER BY s.created_at DESC LIMIT ?""", (limit * 10,))
        rows = await cur.fetchall()
    finally:
        await db.close()

    by_unit: dict[str, list] = {}
    for r in rows:
        by_unit.setdefault(r[2], []).append(r)
    picked = []
    while len(picked) < limit and any(by_unit.values()):
        for unit in list(by_unit):
            if by_unit[unit] and len(picked) < limit:
                picked.append(by_unit[unit].pop(0))
    return [{"step_id": r[0], "node": r[1], "unit": r[2], "label": STEPS[r[1]].label,
             "created_at": r[3], "product_title": r[4], "subcategory": r[5]} for r in picked]


async def list_runs(q: str = "", limit: int = 50, offset: int = 0) -> list[dict]:
    like = f"%{q.strip()}%"
    db = await connect()
    try:
        cur = await db.execute(f"""
            SELECT {_RUN_COLS},
              (SELECT COUNT(*) FROM tuning_feedback f JOIN tuning_steps s ON s.step_id = f.step_id
                 WHERE s.run_id = r.run_id) AS feedback_count
            FROM tuning_runs r
            WHERE product_title LIKE ? OR brand_name LIKE ? OR subcategory LIKE ?
            ORDER BY created_at DESC LIMIT ? OFFSET ?""", (like, like, like, limit, offset))
        return [{**_run_row(r[:8]), "feedback_count": r[8]} for r in await cur.fetchall()]
    finally:
        await db.close()


async def get_run(run_id: str) -> dict | None:
    db = await connect()
    try:
        cur = await db.execute(f"SELECT {_RUN_COLS} FROM tuning_runs WHERE run_id = ?", (run_id,))
        row = await cur.fetchone()
        if row is None:
            return None
        cur = await db.execute("""
            SELECT s.step_id, s.seq, s.node, s.unit, s.duration_ms, s.tokens,
              (SELECT COUNT(*) FROM tuning_feedback f WHERE f.step_id = s.step_id),
              EXISTS (SELECT 1 FROM tuning_golden g WHERE g.step_id = s.step_id)
            FROM tuning_steps s WHERE s.run_id = ? ORDER BY s.seq""", (run_id,))
        steps = [{"step_id": s[0], "seq": s[1], "node": s[2], "unit": s[3],
                  "label": STEPS[s[2]].label, "duration_ms": s[4], "tokens": s[5],
                  "feedback_count": s[6], "golden": bool(s[7])}
                 for s in await cur.fetchall()]
    finally:
        await db.close()
    return {**_run_row(row), "steps": steps}


async def get_step(step_id: str) -> dict | None:
    db = await connect()
    try:
        cur = await db.execute("""
            SELECT s.run_id, s.seq, s.node, s.unit, s.output_json, s.duration_ms, s.tokens,
              s.created_at, EXISTS (SELECT 1 FROM tuning_golden g WHERE g.step_id = s.step_id)
            FROM tuning_steps s WHERE s.step_id = ?""", (step_id,))
        row = await cur.fetchone()
        if row is None:
            return None
        cur = await db.execute("""
            SELECT f.feedback_id, COALESCE(a.email, f.author_id), f.source, f.verdict, f.comment,
              f.correction, f.status, f.created_at
            FROM tuning_feedback f LEFT JOIN accounts a ON a.account_id = f.author_id
            WHERE f.step_id = ? ORDER BY f.created_at""", (step_id,))
        cols = ("feedback_id", "author", "source", "verdict", "comment", "correction",
                "status", "created_at")
        feedback = [dict(zip(cols, f)) for f in await cur.fetchall()]
    finally:
        await db.close()

    run_id, seq, node, unit = row[0], row[1], row[2], row[3]
    state = await step_input(run_id, seq)
    reads = STEPS[node].reads
    return {
        "step_id": step_id, "run": await _run_summary(run_id), "seq": seq, "node": node,
        "unit": unit, "label": STEPS[node].label, "high_risk": STEPS[node].high_risk,
        "duration_ms": row[5], "tokens": row[6], "created_at": row[7], "golden": bool(row[8]),
        "input": dump_state({k: state[k] for k in reads if k in state}),
        "output": json.loads(row[4]),
        "feedback": feedback,
    }


async def _run_summary(run_id: str) -> dict:
    db = await connect()
    try:
        cur = await db.execute(f"SELECT {_RUN_COLS} FROM tuning_runs WHERE run_id = ?", (run_id,))
        return _run_row(await cur.fetchone())
    finally:
        await db.close()


async def add_feedback(step_id: str, author_id: str, verdict: str, comment: str,
                       correction: str) -> dict:
    if verdict not in VERDICTS:
        raise ValueError(f"Verdict must be one of: {', '.join(VERDICTS)}")
    if verdict != "good" and not comment.strip():
        raise ValueError("Say what is wrong in the comment.")
    feedback_id = f"fb_{uuid.uuid4().hex[:16]}"
    db = await connect()
    try:
        cur = await db.execute("SELECT 1 FROM tuning_steps WHERE step_id = ?", (step_id,))
        if await cur.fetchone() is None:
            raise LookupError(step_id)
        await db.execute(
            "INSERT INTO tuning_feedback (feedback_id, step_id, author_id, source, verdict, "
            "comment, correction, status, created_at) VALUES (?, ?, ?, 'reviewer', ?, ?, ?, "
            "'open', ?)",
            (feedback_id, step_id, author_id, verdict, comment.strip(), correction.strip(),
             datetime.now(timezone.utc).isoformat()))
        await db.commit()
    finally:
        await db.close()
    return {"feedback_id": feedback_id, "status": "open"}


async def set_golden(step_id: str, added_by: str, golden: bool) -> bool:
    """Mark or unmark a step as a golden case for its unit. False if no such step."""
    db = await connect()
    try:
        cur = await db.execute("SELECT unit FROM tuning_steps WHERE step_id = ?", (step_id,))
        row = await cur.fetchone()
        if row is None:
            return False
        if golden:
            await db.execute(
                "INSERT OR IGNORE INTO tuning_golden (unit, step_id, added_by, added_at) "
                "VALUES (?, ?, ?, ?)",
                (row[0], step_id, added_by, datetime.now(timezone.utc).isoformat()))
        else:
            await db.execute("DELETE FROM tuning_golden WHERE step_id = ?", (step_id,))
        await db.commit()
    finally:
        await db.close()
    return True
