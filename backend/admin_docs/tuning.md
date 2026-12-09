# Agent tuning

Reviewers look at what an agent was given and what it produced, and say
whether it got it right. Later phases turn that feedback into guidelines that
are added to the agent's prompt.

## Status

| Phase | What | State |
|---|---|---|
| 1 | Capture every run, review screen, feedback, golden set | **Live** |
| 2 | Tuning agent proposes guidelines, tested on the golden set, admin approves | Planned |
| 3 | Auto-apply on test pass, queue priority, customer feedback intake | Planned |

## Who can use it

| Role | Can |
|---|---|
| `reviewer` | Open `/review`, browse runs, give feedback |
| `admin` | Everything a reviewer can, plus mark golden cases |
| `member` | Nothing here |

Set the role in the admin panel, or create one from the command line with
`python manage_accounts.py create someone@example.com --reviewer`.

## What gets captured

Every analysis run, from the browser or the API, is recorded step by step:

- the run's input (the listing) is stored once;
- each of the 10 steps stores only what it returned, plus duration and tokens;
- a step's input is rebuilt on demand from the run input and the outputs of
  the steps before it.

Runs are deleted after `TUNING_RETENTION_DAYS` (90 by default), **unless** one
of their steps has feedback or is a golden case. Cleanup runs at startup and
once a day. A capture failure is logged and never breaks the customer's run.

Captured runs contain customer listings. Reviewers see them; they do not see
which account ran them.

## Units

Feedback is grouped by *unit*, which is what guidelines will attach to:

| Unit | Steps |
|---|---|
| `input_parser`, `category_classifier`, `competitor_analyzer`, `listing_analyzer`, `recommendation_engine`, `rewrite_generator` | one step each |
| `scoring` | `competitor_scorer`, `benchmark_scorer`, `rewrite_verifier`. Shared, so everything is scored by the same rules |
| `scout` | `competitor_scout`: the scout service decides who the competitors are |

`scoring` and `scout` are high-risk: changes to them will always need an admin.

## Giving good feedback

- **Verdict**: good, partly right, or wrong.
- **Comment**: required unless the verdict is good. Say what is wrong and why.
- **What it should have produced**: optional, but the most useful thing for the
  tuning agent. Write the corrected part, not the whole output.

Feedback on one case is a data point; the tuning agent (phase 2) will be told to
prefer narrow rules (one subcategory) over broad ones when a mistake looks
specific.

## Golden set

Admins mark good examples as golden from the step page. Aim for 5-10 per unit,
across both verticals. In phase 2, every proposed guideline is tested on these
cases before it can go live.

To create candidates without waiting for customer runs, run the 12 eval
listings through the pipeline once (real model calls; it asks first):

```bash
cd backend && python evals/seed_golden.py
```

## Where it lives

| Part | Path |
|---|---|
| Step registry (units, what each step reads) | `backend/tuning/registry.py` |
| Capture, input rebuild, purge | `backend/tuning/capture.py` |
| Review queries | `backend/tuning/review.py` |
| API | `/api/review/*` (reviewer), `/api/admin/golden/{step_id}` (admin) |
| Tables | `tuning_runs`, `tuning_steps`, `tuning_feedback`, `tuning_golden` in `auth.db` |
| UI | `frontend/src/app/review/` |
| Tests | `backend/tests/test_tuning_review.py` |
