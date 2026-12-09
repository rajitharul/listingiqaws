"""
Run the eval fixtures through the real pipeline once, captured for review.

Each run appears in the review screen like a customer run, under the account
id `__seed__`. Admins then mark the good examples as golden cases per agent.
This calls the real model and competitor providers, so it costs money; it
asks before spending.

    python evals/seed_golden.py                 # all 12 fixtures
    python evals/seed_golden.py weak-magnesium  # only these ids
"""
from __future__ import annotations

import asyncio
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from agents.llm_client import get_usage, start_usage_tracking
from agents.orchestrator import run_full_pipeline
from evals.run_eval import load_fixtures
from models.schemas import ListingInput
from tuning import capture


async def main() -> int:
    fixtures = load_fixtures(sys.argv[1:] or None)
    print(f"  {len(fixtures)} full pipeline runs, real model and provider calls.")
    if input("  Proceed? [y/N] ").strip().lower() not in ("y", "yes"):
        return 1
    for f in fixtures:
        start_usage_tracking()
        cap = await capture.start_run(f"seed-{f['id']}", "__seed__", ListingInput(**f["listing"]))
        try:
            await run_full_pipeline(ListingInput(**f["listing"]), session_id=f"seed-{f['id']}")
            print(f"  ok    {f['id']:<24} {cap.run_id if cap else '(not captured)'}  "
                  f"{get_usage().total_tokens:,} tokens")
        except Exception as e:
            print(f"  FAIL  {f['id']:<24} {e}")
    print("\n  Mark golden cases from /review (admins see a 'Golden' toggle on each step).")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
