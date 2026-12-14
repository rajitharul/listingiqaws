# AgentCore in ListingIQ

**Amazon Bedrock AgentCore** is a set of AWS services for running AI agents in
production. It is not a framework: you keep writing the agent with whatever you
like (here, LangGraph and the OpenAI API), and AgentCore supplies the parts
around it that every agent needs: somewhere to run, memory, tracing, identity,
tools.

Each part is a separate service you can adopt on its own. ListingIQ uses three:

| Service | What it gives you | Used here |
|---|---|---|
| **Runtime** | Runs your agent's container, one isolated microVM per session | **Yes**: the whole pipeline |
| **Memory** | Short-term events and long-term, model-extracted memories | **Yes**: brand guidelines and feedback |
| **Observability** | Traces, spans and metrics in CloudWatch | **Yes**: one trace per analysis |
| Identity | Stores API keys and OAuth tokens for agents | Not yet: keys are runtime env vars |
| Gateway | Turns APIs and functions into tools agents can call | Not yet |
| Policy | Rules on what an agent's tools may do | Not yet |
| Browser, Code Interpreter | A managed browser and a code sandbox | Not used: Firecrawl reads pages |
| Evaluations | Scores an agent's outputs automatically | Not yet |

## The split: what runs where

```
Browser ─► Dokploy server: frontend ─► backend
             login, quotas, billing, run capture, SSE to the browser
                                │  InvokeAgentRuntime (IAM key, streamed)
                                ▼
             AgentCore Runtime  listingiq_pipeline   (agentcore_app.py)
               the 10-node LangGraph pipeline, /api/extract
                │ calls back over HTTPS                │ reads
                ▼                                      ▼
   Dokploy: scout service (X-Scout-Key)        AgentCore Memory
   Dokploy: backend /internal/cache (X-Cache-Key)   (brand guidelines)
```

The web app stays on the Dokploy server. Only the **agent work** moves to AWS.
Everything that owns users and money stays in the backend: the Runtime never
sees an account's password, quota or bill.

**The switch is one variable.** `AGENTCORE_RUNTIME_ARN` on the backend. Empty:
the graph runs inside the backend, as it always did. That is also the rollback.

---

## 1. Runtime

### Concepts

- **Agent runtime.** A container image you give AWS. It must be **linux/arm64**
  and serve two routes on **port 8080**: `POST /invocations` (do the work) and
  `GET /ping` (health). The Python SDK `bedrock-agentcore` provides both:
  `BedrockAgentCoreApp()` plus an `@app.entrypoint` function.
- **Invocation.** One call to `InvokeAgentRuntime` with a JSON payload. If the
  entrypoint is an async generator, every `yield` is streamed back as a
  server-sent event (`data: {...}`), so the caller sees progress live.
- **Session and microVM.** Each `runtimeSessionId` gets its **own isolated
  microVM**: its own memory, its own process. Two customers' runs can never see
  each other's data. Reuse an id and you reach the same warm VM; use a new id and
  you get a new one. Session ids must be at least 33 characters.
- **Lifecycle.** A session is stopped after the **idle timeout** (no work) or the
  **max lifetime**, whichever comes first.
- **Ping status.** `/ping` answers `Healthy` (idle) or `HealthyBusy` (working).
  AgentCore uses it to decide whether a session is idle. Long work must report
  busy, or it can be stopped mid-run.
- **Versions and endpoints.** Every update (new image, env var, setting) creates
  a new **version**. An **endpoint** points at a version; `DEFAULT` always
  follows the latest.
- **Inbound auth.** Who may invoke the runtime: IAM (an AWS identity with
  `bedrock-agentcore:InvokeAgentRuntime`) or JWT from your own identity provider.
- **Execution role.** The IAM role the runtime itself runs as, for what *it* may
  call in AWS: pull its image from ECR, write logs and traces, read memory.
- **Pricing.** Consumption based: CPU only while actively working, memory for
  the session's life. Waiting on OpenAI is nearly free.

### How ListingIQ uses it

| Piece | Where |
|---|---|
| Entrypoint | `backend/agentcore_app.py`. Actions `pipeline` and `extract`. Yields `node`, `result`, `usage`, `error` events |
| Image | `backend/Dockerfile.agentcore`, `requirements-agentcore.txt` (no FastAPI: its pins conflict with the SDK) |
| Build | `buildspec.agentcore.yml`: AWS CodeBuild on an **ARM** environment builds from GitHub, pushes to ECR tagged with the commit |
| Caller | `backend/agentcore_relay.py`: invokes on a worker thread (boto3 is synchronous), turns events back into what local code produces |
| Seam | `main.py` → `_graph_updates()`: identical `{node: output}` updates, local or remote |
| Settings | runtime `listingiq_pipeline`, ap-south-1, microVM, consumption based, IAM inbound auth, idle timeout 15 min, max lifetime 15 min |

Rules this design keeps:

- **A fresh session per run** (`<session_id>-<uuid>`), so runs never share a VM.
- **Never retried.** A retry would run, and pay for, the whole pipeline again.
- **Usage travels with the run.** The runtime has no database, so it streams a
  `usage` event (every model call's tokens) and the backend bills the account.
  It is sent even when the run fails, because failed runs are billed too.
- **A client that leaves is still billed.** Closing the tab does not stop the
  run in AWS, so the relay waits for its `usage` event and bills it anyway.
- **The Runtime cannot open the backend's SQLite.** Caches are read and written
  through the backend's `/internal/cache` routes (`providers/cache_api.py`),
  which keep the rule that estimated data is never cached.
- **Errors keep their meaning.** An `error` event is raised as the exception the
  local code would have raised, so an upstream model failure is still a 502.

### Lessons learned (each one broke a real run)

| Symptom | Cause | Fix |
|---|---|---|
| "You must specify a region" | boto3 reads `AWS_DEFAULT_REGION`, not `AWS_REGION`, outside AWS's own compute | Region taken from the ARN itself |
| Run cut off after ~60 s, "Failed to build response" | Idle timeout was 1 min, and `/ping` said `Healthy` during the run | Runtime reports `HealthyBusy` for the whole run (`app.add_async_task`); idle timeout 15 min |
| Every stage reached the browser one stage late | boto3's `iter_lines()` waits for 1024 bytes before yielding | `_lines()` reads with `read1()`: whatever has arrived, at once |
| A cut stream looked like a half result | Nothing checked the stream ended properly | Every run ends with `usage`; without it the relay raises a clear error |

---

## 2. Memory

### Concepts

- **Memory resource.** One store, created once (`listingiq_brand_memory`).
- **Actor.** *Whose* memory this is: a user, a customer, here a brand.
- **Session.** A conversation or thread within an actor.
- **Event (short-term memory).** A raw record you write with `CreateEvent`: a
  message with a role (`USER`, `ASSISTANT`, ...), stored exactly as written,
  readable at once with `ListEvents`. Expires after a set number of days.
- **Strategy.** Tells AgentCore what to *learn* from events. Built-in kinds:
  **user preference** (likes and dislikes), **semantic** (facts), **summary**
  (session summaries), **episodic**. A model runs the extraction in the
  background, about a minute after the event.
- **Memory record (long-term memory).** What a strategy extracted, stored under
  a **namespace** built from a template such as `/brands/{actorId}/`.
- **Retrieval.** `RetrieveMemoryRecords` searches records **by meaning** (a
  query, top K results) within one namespace; `ListMemoryRecords` lists them.

Short-term memory is *what was said*; long-term memory is *what was learned
from it*.

### How ListingIQ uses it

All of it is in `backend/agents/feedback_memory.py`.

| Concept | Here |
|---|---|
| Actor | one brand of one account: `acct_ab12cd34/healthplus`. Two customers with the same brand name never share memory |
| Sessions | `guidelines` (rules typed into the panel) and `feedback` (accepted or rejected suggestions) |
| Events | every guideline and every piece of feedback that teaches something |
| Strategy | **user preference**, named `brand_preferences`, namespace `/brands/{actorId}/` |
| Who writes | the backend on Dokploy: `POST /api/memory/guideline`, `POST /api/feedback` |
| Who reads | the runtime, in `recommendation_engine` and `rewrite_generator`, through `guidance_for(state)` |

Before writing, both agents get a **BRAND MEMORY** block in their prompt: every
guideline verbatim (short-term, exact), plus the learned preferences most
relevant to this listing (long-term, searched by its title). If memory cannot be
reached, they write without it: memory never fails a run.

Without `AGENTCORE_MEMORY_ARN` the same functions use an in-process store, lost
on restart, which is what local development and the tests use.

**Lesson learned.** Retrieving memory is half the job. A guideline placed in the
middle of a long prompt competed with the rubric's 15% weight on *Form
Specificity*, and the model still invented a magnesium form. Where and how
firmly memory enters the prompt decides whether it is obeyed.

**Permissions.** The runtime role may `ListEvents` and
`RetrieveMemoryRecords`; the Dokploy IAM user may also `CreateEvent` and
`ListMemoryRecords`. Both on this one memory's ARN only.

---

## 3. Observability

### Concepts

- **Trace.** Everything that happened for one request, as a tree.
- **Span.** One timed step in that tree (an HTTP call, a model call, a stage),
  with attributes such as model name and token counts.
- **OpenTelemetry (OTel).** The open standard for producing traces. **ADOT**
  (AWS Distro for OpenTelemetry) is AWS's build of it that exports to CloudWatch.
- **Instrumentation.** Libraries that create spans automatically for frameworks
  (HTTP, OpenAI, LangChain), plus any spans you create yourself.
- **Transaction Search.** A CloudWatch account setting that stores every span as
  a structured log, so spans can be searched and the dashboards can read them.
- **GenAI Observability / the runtime's Observability tab.** Dashboards built on
  those spans: sessions, traces, latency, errors, tokens.

### How ListingIQ uses it

- The image starts as `opentelemetry-instrument python agentcore_app.py`, with
  `aws-opentelemetry-distro`, `opentelemetry-instrumentation-openai` and
  `opentelemetry-instrumentation-langchain`.
- `agentcore_app.py` adds one **`stage <node>`** span per pipeline stage, timed
  from the stage boundaries, with its tokens. The automatic LangGraph
  instrumentation gave only one span for the whole run.
- One analysis is one trace:

```
POST /invocations
 ├─ invoke_agent LangGraph
 ├─ stage input_parser … stage rewrite_verifier   (10 stages)
 ├─ openai.chat                                     (each model call, with tokens)
 └─ POST …                                          (scout, Firecrawl, cache, memory)
```

- Plain logs still go to the runtime's log group
  `/aws/bedrock-agentcore/runtimes/listingiq_pipeline-<id>-DEFAULT`, one stream
  per session. Search `Run failed` for errors and `brand memory` for what the
  agents were given.

---

## Operating it

**Deploying an agent change** (anything the runtime runs):

1. Push to `main` on GitHub.
2. CodeBuild → **Start build** → wait for `Image pushed — …:<commit>`.
3. AgentCore → `listingiq_pipeline` → **Update** → set the image tag to the
   commit → wait for **Active**.
4. If the backend changed too, **Deploy** in Dokploy.

**Environment variables.**

| Where | Variables |
|---|---|
| Runtime | `OPENAI_API_KEY`, `OPENAI_MODEL`, `COMPETITOR_PROVIDER`, `FIRECRAWL_API_KEY`, `SCOUT_SERVICE_URL`, `SCOUT_SERVICE_KEY`, `SCOUT_COUNTRY`, `CACHE_API_URL`, `CACHE_API_KEY`, `AGENTCORE_MEMORY_ARN` |
| Dokploy backend | `AGENTCORE_RUNTIME_ARN`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (user `listingiq-dokploy`), `CACHE_API_KEY`, `AGENTCORE_MEMORY_ARN` |

`CACHE_API_KEY` and `SCOUT_SERVICE_KEY` must be identical on both sides.

**Rollback.** Clear `AGENTCORE_RUNTIME_ARN` in Dokploy and deploy: the pipeline
runs on the server again. Older runtime versions stay available too.

**Cost.** Per analysis: OpenAI ~$0.15-0.50, Firecrawl and Serper a few cents,
AgentCore Runtime about 1-3 cents. Memory and spans cost cents per month at
this volume.

## Still to do

- **Identity:** move API keys out of runtime env vars.
- **Gateway and Policy:** expose the scout service as a governed tool.
- **Evaluations:** score recommendations automatically, for example for
  invented product facts.
- The concurrency slot is released when a browser disconnects, although the run
  continues in AWS until it finishes.
- The guidelines panel does not yet load saved guidelines when the page opens.
