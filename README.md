# VeritySQL

## Live local model and paired benchmark

The Windows launcher supports Qwen2.5-Coder-1.5B-Instruct Q4_K_M through
llama.cpp b13895. The optional installer downloads the pinned Windows Vulkan
runtime and model (about 1.15 GB total) and checks their SHA-256 digests.
The assets live in ignored .tools and are already present on the development machine.
This setup is for the native dashboard on port 3000. The Docker service on
3010 runs separately and cannot access a host-only inference endpoint.

After the Phase 2 store initialization, retrieval setup and frontend build:

```powershell
# First-time installation only
.\backend\.venv\Scripts\python backend/local_model.py
.\.tools\llama\llama-server.exe --list-devices
# Set this to the NVIDIA device on the current machine
$env:VERITY_DEVICE = "Vulkan1"
.\backend\.venv\Scripts\python backend/serve.py --qwen
```

The launcher starts inference on 127.0.0.1:8091 with a local key, FastAPI on
8000 and Next.js on 3000. Keep it running. Use the AI workspace schema
selector to compare modes interactively. In another terminal use
`.\backend\.venv\Scripts\python backend/serve.py stop` to stop the native stack.
Keep the service private. Model proposals can pass static checks and still
answer the wrong question. Review the SQL before using results.

To run the paired experiment while the local services are up:

```powershell
$env:VERITY_STORE = "local"
$env:VERITY_PROVIDER = "llamacpp"
$env:VERITY_MODEL = "Qwen2.5-Coder-1.5B-Instruct-Q4_K_M"
$env:VERITY_FORMAT = "compact"
.\backend\.venv\Scripts\python backend/paired.py
```

The runner alternates submission order within each pair and uses four
concurrent requests. Timing includes retrieval, local inference, guards and
result comparison after loading the catalog. No reference SQL or expected
answers are sent to the model. Prompt caching is disabled, temperature is zero,
seed is 42, and both arms have a 512-token generation limit. Model output may
still vary with GPU batching. The compact protocol uses table definitions
and explicit join predicates plus a two-field response. Setting VERITY_FORMAT
to verbose uses the original metadata JSON and six-field response.

## Phase 11 accuracy experiments

See [the accuracy report](evaluation/PHASE11.md). The compact prompt includes
schema-compatible examples, period bounds and relevant metric definitions.
The proposal path can request one correction after a failed preflight. The
normal validation and execution checks still apply. Each generation gets
512 output tokens on llama.cpp. Token totals include the correction.

For the larger local model set `$env:VERITY_SIZE = "3B"` before running the
installer and launcher above. Stop the previous launcher first. The extra
weights require 2.1 GB. In the benchmark terminal use
`$env:VERITY_MODEL = "Qwen2.5-Coder-3B-Instruct-Q4_K_M"`.
Run `backend/paired.py --library` with the same interpreter to create a
separate local verity_library database on first use and score 12 questions.
Only use this option with the dedicated development cluster.

Reports are saved under evaluation/phase11-<size>.json or
evaluation/library-<size>.json. Short runs add -smoke, verbose runs add
-verbose. Detailed SQL stays in .tools/<report-name>.jsonl. To publish a
completed paired store run to the Evaluation lab, copy the selected report
to evaluation/live.json. The [Phase 10 report](evaluation/phase10.json)
remains available separately.

There are 26 query templates with four variants each, plus eight clarification
and eight refusal controls. This is a development set used during retrieval tuning.

## Phase 10 · Private Docker deployment

The local stack runs at **http://127.0.0.1:3010** on Windows through Docker
in Ubuntu 22.04 on WSL. Only the web port is published on loopback. The
API and database use internal container addresses. Keep this unauthenticated
demo private. Use only the synthetic store. No cloud resources are required.

From the repository root in PowerShell:

```powershell
.\deploy.ps1 ps       # service health
.\deploy.ps1 stop     # stop this stack
.\deploy.ps1 start    # restart existing containers
.\deploy.ps1 refresh  # rebuild after edits, then recreate with the same volume
```

Keep the terminal running after start, up or refresh. The launcher waits on
the web container so Windows does not suspend an idle WSL distribution. Run
ps or stop from another terminal. After a Windows reboot use start again.

For a fresh workspace, install the backend environment, run
`backend/setup_retrieval.py` (Phase 6) and use `.\deploy.ps1 up`.
The script expects standalone docker-compose inside Ubuntu-22.04. It generates
passwords once in ignored .tools/deploy.env. Protect that file. Don't regenerate
it for an existing database volume. To use Compose v2 directly, create this
file with independent POSTGRES_PASSWORD and READER_PASSWORD values, then run
`docker compose --env-file .tools/deploy.env -p veritysql10 -f deploy.yaml up -d --build`.
The first start initializes pgvector and the fixture in a separate named volume.
The host store on 55489 and Phase 1 compose.yaml are independent.

Only add OPENAI_API_KEY to the private deployment environment if you intend
to enable paid requests. The container defaults to OpenAI. Local Ollama applies
to the native setup. Deployment changes and new reports require a refresh.
The dashboard image contains a snapshot of the synthetic store.

### Benchmarking

Run from backend with VERITY_STORE=local and the native Phase 2 fixture running.
Use the locked virtual environment. These commands overwrite their named reports.

```powershell
$env:VERITY_STORE = "local"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python score.py
.\.venv\Scripts\python measure_retrieval.py
.\.venv\Scripts\python measure_semantic.py
.\.venv\Scripts\python measure_semantic.py --business
```

[Reference timings](evaluation/reference.json) measure a sequential pass of
validated, question-aware execution and result comparison on a preloaded catalog.
They exclude HTTP, discovery and model inference. Percentiles use nearest rank.
The fixture is a development set. No independent generalization claim is implied.

For live model scoring configure the native provider (Phase 4), then run
`score.py --live --mode hybrid --limit 3` with the same interpreter for three
requests, or `score.py --live --mode both --limit 120` for up to 240 billable
requests. This explicitly runs generated queries through the guard on the
synthetic store. A control question never executes SQL. Query matches require
the saved row and column order and numerically equivalent values. Held, invalid,
truncated or missing proposals count against the SQL score. Clarification and
decline scores check action choice only. Output evaluation/live.json records
per-case outcomes and elapsed times, without generated SQL or result rows.
For the browser checks set VERITY_TEST_RUNNING=docker and run
`npx.cmd playwright test` from frontend while the Docker stack is healthy.

## Phase 9 · Analytics dashboard

On this Windows workspace the synthetic store and production frontend are already built.
Run from the project root and visit http://127.0.0.1:3000.

```powershell
.\backend\.venv\Scripts\python backend/serve.py
```

Stop with Ctrl+C or run the same command with `stop` appended in a second terminal.
The launcher uses the local fixture on 55489 and FastAPI on 8000. It leaves a
previously running fixture online. For a fresh checkout, first follow the
Python and Phase 2 fixture setup, install retrieval assets (Phase 6), then
run `npm.cmd ci` and `npm.cmd run build -- --webpack` in frontend.

The overview compares completed orders in the full or half year of 2025
against the matching 2024 period. Customers are distinct buyers in each
period. Select a metric card to change the trend. When live reports fail,
the overview labels the bundled fixture snapshot. Regenerate it from backend
with the synthetic store running, VERITY_STORE=local and `uv run python dashboard.py`.
Rebuild the frontend after regenerating. Never bundle private store data.

Choose a suggested query and Run SQL to try the guarded executor without an
LLM. Try Verification → Load double-counting example → Verify to inspect a hold.
Conversation preview is local. Draft SQL requires a provider (Phase 4).
Query history uses sessionStorage for up to 50 checks or executions per tab,
including question text and SQL. Clear it in Query history. Evaluation lab
reads saved benchmarks. The knowledge base is read-only. Keep the app on loopback.

For browser tests, start only the Phase 2 store. With ports 3019 and 8000
free and Chrome installed, run `npx.cmd playwright test` from frontend after
the production build. Tests start their own web and API servers.

## Local setup

Use Docker Compose v2, Python 3.11+, uv and Node 24. Run from the project root in PowerShell.
Generate two local credentials once. Keep .env private.

```powershell
if (!(Test-Path .env)) {
  "POSTGRES_PASSWORD=$([guid]::NewGuid())","READER_PASSWORD=$([guid]::NewGuid())","PG_PORT=55432" | Set-Content .env -Encoding ascii
}
docker compose up -d --wait db
```

Only the database runs in Compose. The first startup creates pgvector and a reader
with SELECT on future analytics tables created by postgres. Changing .env later
does not update passwords inside an existing database volume.
Use `docker compose stop db` to stop the service and preserve data.

### API terminal

```powershell
Set-Location backend
uv sync --locked
uv run python -m pytest -q
uv run uvicorn main:app --host 127.0.0.1 --port 8000
```

On this machine you can substitute `..\.tools\bin\uv.exe` for uv.
With the installed environment, `.\.venv\Scripts\python -m uvicorn main:app` also works.

### Web terminal

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev -- --hostname 127.0.0.1
```

Visit http://localhost:3000 for live checks or http://127.0.0.1:8000/docs for API docs.
The page checks FastAPI on each request. GET /health checks the API alone.
GET /ready returns 503 until PostgreSQL, the reader session and pgvector pass.
An unchecked status means a prerequisite failed. The reader check confirms role
and transaction mode only. Generated SQL must still pass independent checks in future phases.

For a production compile run `npm.cmd run build -- --webpack` from frontend.

## Phase 2 · Store and evaluation

The local PostgreSQL 17 fixture lives in `.tools/store`, separate from Compose.
It is already initialized on this machine. Run in PowerShell from the project root.

```powershell
$python = ".\backend\.venv\Scripts\python.exe"
& $python backend/store.py start
& $python backend/evaluate.py
& $python backend/store.py stop
```

On a fresh checkout install the Python dependencies above and use
`& $python backend/store.py init` instead of start the first time. Set PG_BIN
if PostgreSQL 17 is outside its default Windows directory. Init creates a
loopback-only cluster on port 55489, generates credentials in the ignored
`.tools/store/.env`, starts PostgreSQL and loads the store. Keep this directory
private. The local fixture uses no vector extension. To point FastAPI at it,
 set VERITY_STORE to local as shown below.
The vector check will remain false on this installation.

Alternatively, with the Phase 1 Compose service running and an empty analytics
schema, use `& $python backend/store.py seed --compose` once, then
`& $python backend/evaluate.py --compose`. Seeding creates tables in a
transaction and fails if they already exist. It does not replace existing data.

### Evaluation contract

[Cases](evaluation/cases.json) include 26 SQL templates with four variants each,
eight clarification prompts and eight requests outside the read-only role.
Only show the question and business rules to a future model. Keep SQL and
[expected rows](evaluation/expected.json) private. Split by template number
before using examples for training or retrieval to avoid leaking near-duplicates.

- All amounts are INR. Decimal results are strings to preserve precision.
- Completed order value is orders.total after coupons, before refunds.
  Net revenue subtracts all refunds against those completed orders, including
  refunds issued after the selected period. Failed payments contribute nothing.
- Use placement date for order periods. H1 is January through June and H2
  is July through December. The fixture covers 2024–2025.
- Use the order's address for city. Merchandise subtotals use historical item
  prices. Rank ties by ascending returned ID or name.
- The runner checks data integrity and replays trusted SQL as verity_reader.
  It does not evaluate model output. Score clarify and decline separately.
  The snapshot comes from the reference SQL, with independent checks for
  order totals, payments, refunds and aggregate revenue. It is not a human audit.
- The generator uses PostgreSQL's seeded random stream. Version or execution
  plan differences may change generated rows. Investigate differences before
  using `--snapshot`, which replaces the stored answers.

## Phase 3 · Schema discovery

Run from the root after installing the updated backend lockfile with uv sync --locked
in backend. The local option uses the existing Phase 2 reader and needs no model key.

```powershell
Set-Location backend
$env:VERITY_STORE = "local"
.\.venv\Scripts\python store.py start
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m uvicorn main:app
# After Ctrl+C
.\.venv\Scripts\python store.py stop
Remove-Item Env:VERITY_STORE
```

- [GET /schema](http://127.0.0.1:8000/schema) reads the analytics base tables
  accessible to the configured reader on each call. It returns typed columns,
  nullability, comments, primary keys, indexes and foreign keys. Partition children
  and views are excluded. No sample data is read. Treat comments as untrusted text.
- [GET /schema/paths](http://127.0.0.1:8000/schema/paths?source=orders&target=regions)
  lists up to five simple routes by hop count (limit 1–10). Each pair in columns
  is ordered source then target. Combine all pairs in a step with AND.
  A reverse foreign key can multiply rows unless its child columns cover a unique
  key. Cardinalities describe constraints, not observed counts. A nullable FK
  can lose rows in an inner join. Choose routes by meaning: orders → addresses →
  regions gives delivery location, while orders → employees → regions gives the
  employee location. Self joins are excluded from route search.

## Phase 4 · Generate SQL proposals

Configure the root .env (ignored by Git). For OpenAI set OPENAI_API_KEY locally.
The default model is gpt-5.4-mini. Requests send the question, store rules,
table and column names, types and relationships to OpenAI. They omit row data,
comments and reference answers. Keep questions free of secrets. Calls may incur charges.
For local generation set VERITY_PROVIDER=ollama and VERITY_MODEL to an installed
local model served at 127.0.0.1:11434. Neither adapter falls back to another provider.

Start the local store and API as in Phase 3. Restart the API after changing settings.
In another PowerShell terminal:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/agent/propose -ContentType application/json -Body '{"question":"How many completed orders shipped to Chennai?"}'
```

The response includes action (query, clarify or decline), message, tables, plan,
assumptions and nullable sql. Treat every draft as untrusted. The endpoint checks
response shape and declared table names only. It never runs generated SQL.
Keep this development service on loopback.

With the store running, use the following from the project root for a paid or
local smoke run. The default selects one case per action. The full run makes
120 requests. Output files must be new. Provider errors stop the run.

```powershell
$env:VERITY_STORE = "local"
.\backend\.venv\Scripts\python backend/benchmark.py
.\backend\.venv\Scripts\python backend/benchmark.py --limit 120 --output baseline-full.jsonl
```

Scores measure only whether the selected action matches the case label.
Generated SQL is recorded for later validation. Phase 2 evaluate.py remains
restricted to trusted reference SQL.

## Phase 5 · Validate and run a draft

Run `uv sync --locked` in backend for SQLGlot and pglast, then start the local
store and API as in Phase 3. No model key is needed to test the SQL endpoints.

```powershell
$body = @{sql="SELECT status, count(*) FROM orders GROUP BY status ORDER BY status"} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/sql/validate -ContentType application/json -Body $body
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/sql/execute -ContentType application/json -Body $body
```

For agent output, submit only the sql field for action query. Validation parses
the statement, checks a restricted PostgreSQL SELECT grammar and resolves physical
tables against the reader catalog. Plain EXPLAIN checks identifiers and estimates
cost. Execution always repeats validation in its own read-only transaction.
Draft generation remains separate. A passing check cannot prove business correctness.

- The local policy permits one SELECT with optional nonrecursive CTEs, explicit
  joins, common analytics functions and supported scalar casts. Unsupported syntax
  can be rejected even when it is valid PostgreSQL.
- The reader can access analytics base tables. For this fixture, the API projects
  customers to id and joined, and reviews to id, item_id and rating. Schema
  discovery still lists column metadata. Direct database access is outside
  these API restrictions. Review grants and sensitive fields before adding tables.
- Limits are 12,000 input characters, 20 relation references, 250,000 planner
  cost units, a 5-second per-statement timeout and 1-second lock timeout.
  Up to 200 rows are returned with a truncation flag. Reports over 512,000
  serialized bytes are rejected after fetching. Decimal amounts are strings.
- Run pytest with VERITY_STORE=local and the fixture started to replay all 104
  trusted SQL cases through the guarded executor and compare saved results.
  The development API has no user authentication or tenant isolation. Keep it
  on loopback with the synthetic database.

## Phase 6 · Hybrid schema retrieval

In backend, run `uv sync --locked` and `uv run python setup_retrieval.py` once.
This downloads pinned minishlab/potion-base-8M files and the o200k_base tokenizer
into the ignored .tools directory. Start the store and API as in Phase 3.
The preview requires no LLM key.

```powershell
$body = @{question="Show net revenue after refunds for completed orders"} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/schema/retrieve -ContentType application/json -Body $body | ConvertTo-Json -Depth 12
```

POST /agent/propose defaults to hybrid. Append ?mode=full for the baseline.
POST /schema/retrieve also accepts mode=lexical or mode=ranked and k=1..12.
The preview shows the schema sent to the model and a separate retrieval trace.
The default five seed tables are ranked by rare word matches, table identifiers
and cosine similarity. A process-local cache holds embeddings keyed by visible
schema text. Graph expansion adds intermediate tables, tied shortest routes,
one-to-one children and the order header for item facts. Tables with more
than 16 columns can be narrowed to matched fields and required join keys.
The model sees no row samples or database comments. SQL validation stays independent.
Small schemas, missing weights and weak matches can return full context.

With the store running and VERITY_STORE=local, run
`uv run python measure_retrieval.py` in backend to regenerate
[retrieval results](evaluation/retrieval.json). Lexical uses words alone,
ranked adds embeddings, and hybrid adds graph and store rules. The report
compares retrieved names against every physical table used by reference SQL,
including potentially redundant joins. Token counts cover the serialized
schema alone. These are development results on the same 26 question templates
used to refine retrieval. They do not measure generated SQL correctness.
For a separate live action benchmark, pass --mode hybrid to benchmark.py
with a fresh output path. Its default remains full.

## Phase 7 · Semantic verification

Both Phase 5 endpoints now include a semantic report after the SQL guard and
PostgreSQL planning checks. Check `executed` before reading rows. A review
response is HTTP 200 with `executed: false`, no rows, and findings explaining
the risk and suggesting a correction. A guard rejection still returns HTTP 422.
The proposal endpoint remains draft-only.

```powershell
$sql = "SELECT SUM(o.total) FROM orders o JOIN order_items i ON i.order_id = o.id"
$body = @{sql=$sql} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/sql/validate -ContentType application/json -Body $body | ConvertTo-Json -Depth 10
```

This example repeats each order amount for every item. To total all orders,
use SELECT SUM(total) FROM orders. To restrict orders by matching items,
consider EXISTS. SUM(DISTINCT total) can discard different orders of equal value.

The verifier uses SQLGlot scopes and directed uniqueness relationships. It
checks explicit join keys, parent metrics repeated by child rows, independent
child branches, and common grouped subqueries. A unique subset of a composite
foreign key is accepted when it identifies the parent. Review is conservative.
Intentional weighting, non-key joins and counting joined rows can trigger it.
Complex derived expressions, correlated filters and nested projections can
hide issues. The status no_issue_detected is not a guarantee of correctness.
Executed results include advisory notes for empty, all-null or truncated output.

Run `uv run python measure_semantic.py` in backend with VERITY_STORE=local
and the fixture running. The offline runner executes only the versioned
[paired controls](evaluation/semantic_cases.json) under the reader role, including
intentionally wrong queries, to confirm each pair produces different results.
Never substitute user or model input into that runner. The [report](evaluation/semantic_results.json)
also tracks false alarms across the 104 reference queries. These are development
checks. SQL alone does not tell the verifier whether the user intended completed
orders only or historical rather than current prices.

## Phase 8 · Business definitions and conversations

Run `uv sync --locked` in backend. The API loads [business.yaml](backend/business.yaml)
on startup. Restart after editing it. GET /business lists the metric definitions,
aliases and supported shipping cities. Gross revenue uses completed order totals
after coupons and before refunds. Net revenue subtracts refunds at order grain.
Merchandise value uses historical item prices. AOV averages completed orders.
Aliases, status requirements and prompt definitions are configurable. New
calculation types also require a verifier implementation in business.py.

With FastAPI running, try a conversation in PowerShell. Preview mode needs
neither PostgreSQL nor a model key and updates memory just like a regular turn.

```powershell
$api = "http://127.0.0.1:8000/agent"
$options = @{ Method = "Post"; ContentType = "application/json" }
$turn = @{ question = "Show revenue in January 2025"; preview_only = $true }
$reply = Invoke-RestMethod @options -Uri "$api/chat" -Body ($turn | ConvertTo-Json)
$reply.context
$turn.conversation_id = $reply.conversation_id
foreach ($question in "Net", "Now February", "Only Bangalore", "Compare with last year") {
    $turn.question = $question
    $reply = Invoke-RestMethod @options -Uri "$api/chat" -Body ($turn | ConvertTo-Json)
    $reply.context
}
Invoke-RestMethod @options -Uri "$api/forget" -Body (@{conversation_id=$turn.conversation_id} | ConvertTo-Json)
```

Without preview_only, POST /agent/chat uses the configured provider for resolved
requests and validates query proposals against PostgreSQL without running them.
Review the resolved text, action, proposal and findings. For execution send
`proposal.sql` as sql and `context.resolved` as question to POST /sql/execute.
Both SQL endpoints use the optional question for intent checks. Omitting it
keeps Phase 7 behavior. A review response holds execution. A model refusal
does not replace the previous context.

Send a single change per follow-up, for example "Only Pune", "All cities",
"Group by month", "All time" or "Remove comparison". Use new_topic=true to
ignore prior context. Resolution uses English patterns, so check context.resolved
before acting on complex changes. The checks recognize common SQL forms and
do not establish whether every date, location or grouping matches the request.

Keep conversation IDs private. They grant access to the latest resolved
question and context, held in one API process for 30 minutes of inactivity
with a maximum of 256 conversations. Restarting clears memory. No query
results or generated SQL are retained by this store. Use one worker locally.

With VERITY_STORE=local and the fixture running, execute
`uv run python measure_semantic.py --business` from backend to regenerate
[business results](evaluation/business_results.json). Without the flag the
runner retains the Phase 7 SQL-only comparison.

## Phase 12 intelligent planning

Choose Adaptive SQL planner in the workspace or use mode=planned on the chat
and proposal endpoints. Pass planned=true and the resolved question when
validating or executing edited SQL. See [results and reproduction](evaluation/PHASE12.md).
