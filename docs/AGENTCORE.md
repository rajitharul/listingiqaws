# Running the agent work on AWS AgentCore

The web app stays on the Dokploy server. Only the agent work — the 10-node
pipeline and `/api/extract` — runs in an **AgentCore Runtime**.

```
Browser ─► Dokploy: frontend ─► backend (login, quotas, billing, capture, SSE)
                                   │  InvokeAgentRuntime (IAM, streaming)
                                   ▼
                     AgentCore Runtime: listingiq_pipeline  (backend/agentcore_app.py)
                                   │  calls back over HTTPS
                ┌──────────────────┴──────────────────┐
   Dokploy: scout service (X-Scout-Key)   Dokploy: backend /internal/cache (X-Cache-Key)
```

| Where | What |
|---|---|
| `backend/agentcore_app.py` | The Runtime entrypoint. Streams `node`, `result`, `usage`, `error` events |
| `backend/agentcore_relay.py` | Backend side: invokes the Runtime, bills usage, raises errors as local code would |
| `backend/providers/cache_api.py` | The Runtime's path to the caches, which stay in the backend's SQLite |
| `main.py` `/internal/cache/*` | The cache routes. 404 without `X-Cache-Key`; refuse estimated data |
| `backend/Dockerfile.agentcore` | ARM64 image, `requirements-agentcore.txt` (no FastAPI: its pins conflict with the SDK) |
| `tests/test_agentcore.py` | Offline: real entrypoint in-process, JSON round trip, billing, capture, cache rules |

**Switch:** `AGENTCORE_RUNTIME_ARN` on the backend. Empty runs everything on the
server as before — that is also the rollback.

## 1. Build and push the image

Use one region throughout (`us-east-1` below).

```bash
export AWS_REGION=us-east-1
export ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
export REPO=$ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com/listingiq-agentcore

aws ecr create-repository --repository-name listingiq-agentcore
aws ecr get-login-password | docker login --username AWS --password-stdin ${REPO%/*}
docker buildx build --platform linux/arm64 -f backend/Dockerfile.agentcore \
  -t $REPO:v1 --push backend
```

## 2. The Runtime's role

`trust.json`:

```json
{"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
  "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
  "Action": "sts:AssumeRole",
  "Condition": {"StringEquals": {"aws:SourceAccount": "ACCOUNT_ID"}}}]}
```

`runtime-policy.json` (pull the image, write logs and traces):

```json
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow", "Action": ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"],
   "Resource": "arn:aws:ecr:us-east-1:ACCOUNT_ID:repository/listingiq-agentcore"},
  {"Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*"},
  {"Effect": "Allow", "Action": ["logs:CreateLogGroup", "logs:CreateLogStream",
   "logs:PutLogEvents", "logs:DescribeLogStreams", "logs:DescribeLogGroups"], "Resource": "*"},
  {"Effect": "Allow", "Action": ["xray:PutTraceSegments", "xray:PutTelemetryRecords",
   "cloudwatch:PutMetricData"], "Resource": "*"}]}
```

```bash
aws iam create-role --role-name ListingIQAgentCoreRuntime \
  --assume-role-policy-document file://trust.json
aws iam put-role-policy --role-name ListingIQAgentCoreRuntime \
  --policy-name runtime --policy-document file://runtime-policy.json
```

## 3. Create the Runtime

Generate the shared cache secret once: `openssl rand -hex 32`. It goes here
**and** on the backend.

```bash
aws bedrock-agentcore-control create-agent-runtime \
  --agent-runtime-name listingiq_pipeline \
  --agent-runtime-artifact "{\"containerConfiguration\":{\"containerUri\":\"$REPO:v1\"}}" \
  --role-arn arn:aws:iam::$ACCOUNT:role/ListingIQAgentCoreRuntime \
  --network-configuration '{"networkMode":"PUBLIC"}' \
  --lifecycle-configuration '{"idleRuntimeSessionTimeout":60,"maxLifetime":900}' \
  --environment-variables '{
    "OPENAI_API_KEY": "...", "OPENAI_MODEL": "gpt-4o",
    "COMPETITOR_PROVIDER": "web",
    "FIRECRAWL_API_KEY": "...", "RAINFOREST_API_KEY": "",
    "SCOUT_SERVICE_URL": "https://scout.example.com", "SCOUT_SERVICE_KEY": "...",
    "SCOUT_COUNTRY": "us",
    "CACHE_API_URL": "https://api.example.com", "CACHE_API_KEY": "..."}'
```

Keep the `agentRuntimeArn` it prints. A short idle timeout matters: memory is
billed while a session is alive, and every run uses a fresh session.

To ship a new version later: push `:v2`, then
`aws bedrock-agentcore-control update-agent-runtime` with the same arguments and
the new image.

## 4. Credentials for the backend

An IAM user that can do exactly one thing. `invoke-policy.json`:

```json
{"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
  "Action": "bedrock-agentcore:InvokeAgentRuntime",
  "Resource": ["RUNTIME_ARN", "RUNTIME_ARN/*"]}]}
```

```bash
aws iam create-user --user-name listingiq-dokploy
aws iam put-user-policy --user-name listingiq-dokploy \
  --policy-name invoke --policy-document file://invoke-policy.json
aws iam create-access-key --user-name listingiq-dokploy
```

If that key leaks, someone can run analyses on your bill and nothing else.
Rotate it occasionally.

## 5. Dokploy

**Domains** — the Runtime calls back into the server, so two more are needed:

| Service | Port | Path | Example |
|---|---|---|---|
| `scout` | 8200 | `/` | `scout.example.com` |
| `backend` | 8000 | `/internal` **only** | `api.example.com/internal` |

Expose only `/internal` on the backend's domain. The rest of the API stays
reachable through the frontend, as now.

**Environment tab:**

```
AGENTCORE_RUNTIME_ARN=arn:aws:bedrock-agentcore:us-east-1:...:runtime/listingiq_pipeline-...
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
CACHE_API_KEY=<same value as the Runtime>
```

Redeploy. Run an analysis: progress should look exactly as before, and the
Runtime's log group in CloudWatch (`/aws/bedrock-agentcore/runtimes/...`)
should show the run.

## Checks

- `curl -X POST https://api.example.com/internal/cache/competitor/read -d '{"key":"x"}' -H 'content-type: application/json'`
  must answer **404**. With the right `X-Cache-Key` it answers `{"payload": null}`.
- Admin → usage still rises after a run: usage now arrives from the Runtime.
- Review → the run's steps are captured.

## Known limits (next phases)

- **API keys are plain Runtime environment variables**, visible to anyone with
  read access to the Runtime in the AWS console. Next: AgentCore Identity.
- **Scout stays on the server.** Next: its own Runtime, behind Gateway + Policy.
- A browser that disconnects mid-run does not stop the Runtime. The run
  finishes in AWS, and the relay keeps reading until its usage arrives and
  bills it (`on_abandoned_usage`), so closing the tab is not free. The
  account's concurrency slot is freed at the disconnect, though, so a client
  can have more runs in flight in AWS than its limit by disconnecting repeatedly.
- Not used yet: Memory, Gateway, Policy, Browser, Evaluations.
