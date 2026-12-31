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

## Next phase

Create reproducible e-commerce fixtures and expected answers. Include orders with
multiple items, partial refunds and multiple payments so incorrect joins change totals.
