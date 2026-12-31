# VeritySQL

Phase 1 provides a live system status page and a restricted PostgreSQL connection.
No model key is required. Query generation is planned for a later phase.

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
set PG_PORT and READER_PASSWORD in the API terminal from that file.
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
