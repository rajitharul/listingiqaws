# LangGraph in ListingIQ

LangGraph builds an application as a **graph**: **nodes** (functions) joined by
**edges**, all sharing one **state** object. Each node reads the state, does its
work and returns a *partial* update that is merged back in. The engine decides
what runs next from the edges.

Everything else (streaming, branching, parallelism, persistence,
human-in-the-loop) is built on those three ideas: **state, nodes, edges**.

The long tutorial version of this page is `docs/LANGGRAPH_GUIDE.md` in the
repository.

**Where the graph runs.** The same compiled graph runs in one of two places:
inside the backend process, or in an AWS AgentCore Runtime when
`AGENTCORE_RUNTIME_ARN` is set (see the *AgentCore in ListingIQ* page). The
graph code does not change between the two; only who calls `astream` does.

## Why use LangGraph at all

The pipeline could be ten function calls in a row. LangGraph earns its place
because it gives, for free once the app is a graph:

| Capability | Used here? |
|---|---|
| Streaming progress after every step | **Yes**: drives the live stage list in the UI |
| Tracing every step | **Yes**: LangSmith, and OpenTelemetry spans in AgentCore |
| Wrapping every node with shared behaviour | **Yes**: run capture for agent tuning |
| One shared, typed state for every step | **Yes** |
| Branching on a condition | Not yet |
| Loops (retry until good enough) | Not yet |
| Parallel steps with a merge | Not yet (tried, removed) |
| Persistence, resume, pause for a human | Not yet |

---

## 1. State

**Concept.** One dictionary-like object flows through the whole graph. Its
schema is declared up front. Nodes never mutate it in place; they return the
keys they changed.

**Here.** `backend/agents/graph_state.py` declares `ListingIQState`, a
`TypedDict` with `total=False` (every key optional, because keys appear as nodes
run):

```python
class ListingIQState(TypedDict, total=False):
    listing_input: ListingInput          # set before the run
    session_id: str
    account_id: str                      # set before the run; scopes brand memory
    parsed_listing: ParsedListing        # input_parser
    category: CategoryClassification     # category_classifier
    rubric: ScoringRubric
    competitor_scout_result: CompetitorScoutResult
    competitor_analysis: CompetitorAnalysis
    competitor_benchmark: CompetitorBenchmark
    competitor_benchmark_all: CompetitorBenchmark
    benchmark_cohorts: CompetitorBenchmarkSet
    listing_analysis: ListingAnalysis
    scores: ListingScore
    recommendations: RecommendationResult
    rewrites: RewriteResult
    memory_context: list[MemoryEntry]    # declared, never populated (memory is read in the nodes)
```

The values are Pydantic models from `models/schemas.py`, so every stage hands
the next one validated, typed data.

`listing_input`, `session_id` and `account_id` are the **initial state**: the
caller sets them, no node writes them. Every other key is written by a node.

**Rule to keep.** Each key has exactly one writer (except `rewrites`, which the
verifier deliberately overwrites with measured scores). That is what makes the
graph easy to reason about, and it is the condition for running steps in
parallel later.

## 2. Nodes

**Concept.** A node is an async function `state -> partial update`.

**Here.** Every file in `backend/agents/` ending in a stage name exports a
`*_node` function. The shape is always:

```python
async def benchmark_scorer_node(state: ListingIQState) -> dict:
    scores = ...  # read state["listing_analysis"], state["competitor_benchmark"]
    return {"scores": scores}
```

Nodes do not call OpenAI directly. They call `structured_completion()` in
`agents/llm_client.py`, which provides strict JSON-schema outputs, retries with
backoff, timeouts, an output-token ceiling and per-run token accounting.

**A node can be wrapped.** A node is just a function, so a decorator-style
wrapper can add behaviour to every node without touching any of them.
`orchestrator.py` registers each node as `capture.wrap(name, fn)`: the wrapper
calls the real node, then saves its output, duration and tokens as a step of
the current run, which is what the Review pages show. Capture failures are
logged, never raised, so they can not fail a run.

**A node can read outside the state.** `recommendation_engine` and
`rewrite_generator` call `feedback_memory.guidance_for(state)` before they
write: it fetches the brand's guidelines and learned preferences (AgentCore
Memory, or in-process) for `account_id` + the listing's brand, and adds them to
the prompt. Memory is not a node because only these two nodes need it, and an
outage must not stop the run.

## 3. Edges

**Concept.** Static edges (`add_edge(a, b)`) always go from `a` to `b`.
Conditional edges (`add_conditional_edges`) call a function that picks the next
node from the state. `START` and `END` are the entry and exit.

**Here.** All edges are static and in a single line (`agents/orchestrator.py`):

```
START → input_parser → category_classifier → competitor_scout →
competitor_analyzer → competitor_scorer → listing_analyzer →
benchmark_scorer → recommendation_engine → rewrite_generator →
rewrite_verifier → END
```

## 4. Build, then compile

**Concept.** `StateGraph(...)` plus `add_node` and `add_edge` describe the graph.
`.compile()` validates it and returns a runnable object with `invoke`,
`ainvoke`, `stream` and `astream`.

**Here.** `build_listingiq_graph()` describes it; `get_compiled_graph()` compiles
it once and caches it for the process.

## 5. Running and streaming

**Concept.** `ainvoke` runs to the end and returns the final state. `astream`
yields as the graph runs. `stream_mode` chooses what is yielded:

| `stream_mode` | Yields |
|---|---|
| `"values"` | the whole state after each step |
| `"updates"` | only what each node returned, keyed by node name |
| `"messages"` | model tokens as they are generated |
| `"custom"` | anything a node writes to the stream itself |

**Here.** Two entry points in `backend/main.py`:

- `POST /api/pipeline/stream` uses `astream(stream_mode="updates")`. For every
  update it times the node, merges the update into an `accumulated` dict, and
  sends a `node_complete` server-sent event. When the graph ends it builds the
  `FullPipelineResponse` from `accumulated` and sends `result`.
- `POST /api/pipeline` runs to the end and returns one response: `ainvoke`
  locally; with AgentCore it drains the streaming path instead, so billing and
  capture live in one place.

`"updates"` was chosen because it is small: the UI needs to know *which* node
finished, not the whole state each time.

**One seam for both places.** `_graph_updates()` in `main.py` yields the same
`{node_name: output}` updates whether the graph runs in-process or in
AgentCore. In AgentCore, `agentcore_app.py` runs `astream` and sends each update
as JSON; `agentcore_relay.py` turns them back into typed updates. Everything
downstream (SSE, accumulation, billing) cannot tell the difference.

## 6. Parallelism and reducers

**Concept.** If one node has edges to two nodes, both run in the same
*superstep*. A node with edges coming from both waits for both (a *barrier
join*). If two parallel nodes write the **same** key, LangGraph needs a
**reducer** to merge them, e.g.:

```python
findings: Annotated[list, operator.add]
```

Without one it raises `InvalidUpdateError`.

**Here.** An earlier version ran `competitor_scout` and `listing_analyzer` in
parallel and hit fan-in errors, so the graph was made fully sequential. That was
a reasonable call: runtime is about a minute and sequential code is easy to
debug.

**If revisiting:** `listing_analyzer` only reads `parsed_listing` and `rubric`,
and writes a key nobody else writes, so it can safely run alongside the
competitor branch (`competitor_scout → competitor_analyzer → competitor_scorer`)
with `benchmark_scorer` as the join. Do it on a branch and test the join
carefully.

## 7. Checkpointers, threads and persistence

**Concept.** A *checkpointer* saves the state after every step under a
`thread_id`. That enables resuming after a crash, inspecting past runs
(`get_state`, `get_state_history`), and pausing for a human. Options include
in-memory, SQLite and Postgres savers.

**Here.** Runs pass `config={"configurable": {"thread_id": session_id}}`, and
`SQLITE_CHECKPOINT_PATH` is configured, **but no checkpointer is attached** when
compiling. So nothing is saved between steps: a run that fails at step 9 starts
again from step 1.

**Cheapest win:** compile with an `AsyncSqliteSaver` on `SQLITE_CHECKPOINT_PATH`
(it must live on the `/app/var` volume) and a failed run can resume from its last
completed step, saving the competitor-scoring cost.

## 8. Human-in-the-loop (interrupts)

**Concept.** `compile(interrupt_before=[...])` pauses at a node boundary;
`interrupt()` inside a node pauses mid-node. The run resumes later with
`Command(resume=...)`. Both need a checkpointer.

**Here.** Not used. A natural place: pause after `recommendation_engine` so the
seller can accept or reject recommendations before rewrites are generated. The
feedback endpoints and `agents/feedback_memory.py` were built with this in mind.
Their guidelines and feedback are now read by the two writing nodes (section
2), but nothing pauses the graph for a person yet.

## 9. Conditional edges and loops

**Concept.** A routing function returns the next node's name, which allows
branches and cycles.

**Here.** Not used. Candidates:

- After `competitor_scout`, route to a cheaper path when the cache already holds
  a benchmark for the subcategory.
- After `rewrite_verifier`, loop back to `rewrite_generator` once if no variant
  beats the original score (with a cap on attempts).

## 10. Observability

`llm_client.py` wraps the OpenAI client with LangSmith's `wrap_openai`, so with
`LANGCHAIN_TRACING_V2=true` every model call appears in LangSmith with inputs,
outputs, tokens and latency. LangGraph adds the node structure around them. The
backend also logs every node's duration and output keys.

In AgentCore the graph runs under OpenTelemetry instead: one `stage <node>`
span per node, an `invoke_agent LangGraph` span for the run, and an
`openai.chat` span per model call, all in one trace per analysis. See the
AgentCore page.

---

## Quick map: concept → code

| Concept | Where |
|---|---|
| State schema | `backend/agents/graph_state.py` |
| Nodes | `backend/agents/*_node` functions |
| Graph and edges | `backend/agents/orchestrator.py` → `build_listingiq_graph()` |
| Compile | `orchestrator.py` → `get_compiled_graph()` |
| Run to completion | `main.py` → `/api/pipeline` (`ainvoke`) |
| Stream | `main.py` → `_stream_pipeline` (`astream`, `"updates"`) |
| Local or AgentCore, one seam | `main.py` → `_graph_updates()` |
| Graph in AgentCore | `agentcore_app.py` (`astream`), `agentcore_relay.py` |
| Node wrapper (run capture) | `tuning/capture.py` → `wrap()` |
| Initial state | `listing_input`, `session_id`, `account_id` |
| Brand memory in two nodes | `agents/feedback_memory.py` → `guidance_for()` |
| Thread id | `session_id` from the request |
| Checkpointer | configured path only; not attached |
| Model calls | `backend/agents/llm_client.py` → `structured_completion()` |
| Tracing | LangSmith via `wrap_openai`; OpenTelemetry in AgentCore |
