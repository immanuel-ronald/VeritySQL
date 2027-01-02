import os
from typing import Literal
from agent import context
from retrieval import retrieve
from business import BOOK
from conversation import Memory, Turn, resolve
from dashboard import evaluation, reports
import httpx
from agent import ModelError, ModelSettings, Proposal, Provider, Question, propose
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from catalog import Catalog, discover, routes
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from execution import reviewer, run, Unavailable
from guard import MAX_SQL, Rejected
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parents[1] / ".env", extra="ignore")
    pg_port: int = 55432
    pg_host: str = "127.0.0.1"
    reader_password: SecretStr | None = None


root = Path(__file__).resolve().parents[1]
if os.getenv("VERITY_STORE") == "local":
    # Explicit fixture selection must not mix in Compose credentials.
    from dotenv import dotenv_values

    local = dotenv_values(root / ".tools/store/.env")
    settings = Settings(_env_file=None, pg_host="127.0.0.1", pg_port=int(local["PG_PORT"]),
                        reader_password=local["READER_PASSWORD"])
else:
    settings = Settings()
engine = create_engine(
    URL.create("postgresql+psycopg", username="verity_reader",
               password=settings.reader_password.get_secret_value() if settings.reader_password else None,
               host=settings.pg_host, port=settings.pg_port, database="veritysql"),
    connect_args={"connect_timeout": 3},
    pool_pre_ping=True,
    pool_timeout=3,
)
app = FastAPI(title="VeritySQL")
model_settings = ModelSettings()
memory = Memory()


class SQLRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    planned: bool = False
    sql: str = Field(min_length=1, max_length=MAX_SQL)
    question: str | None = Field(default=None, min_length=1, max_length=2000)


def guarded(sql: str, execute: bool, question=None, planned=False):
    try:
        return run(engine, read_catalog(), sql, execute=execute, question=question, planned=planned)
    except Rejected as exc:
        raise HTTPException(422, str(exc)) from exc
    except Unavailable as exc:
        raise HTTPException(503, "Restricted database unavailable") from exc


@app.post("/sql/validate")
def check_sql(request: SQLRequest):
    return guarded(request.sql, False, request.question, request.planned)


@app.post("/sql/execute")
def execute_sql(request: SQLRequest):
    return guarded(request.sql, True, request.question, request.planned)


@app.post("/agent/propose", summary="Draft unverified SQL without executing it")
def draft(question: Question, mode: Literal["hybrid", "full", "planned"] = "hybrid") -> Proposal:
    try:
        with httpx.Client(timeout=60, trust_env=False) as client:
            provider = Provider(model_settings, client)
            catalog = read_catalog()
            return propose(question, catalog, provider, mode, reviewer(engine, catalog, question.question, mode=="planned"))
    except ModelError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


def read_catalog() -> Catalog:
    try:
        return discover(engine)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Schema discovery unavailable") from exc


@app.get("/business")
def business():
    return BOOK


class Forget(BaseModel):
    conversation_id: str = Field(min_length=20, max_length=80)


@app.post("/agent/forget")
def forget(request: Forget):
    memory.forget(request.conversation_id)
    return {"cleared": True}


@app.post("/agent/chat")
def chat(turn: Turn, mode: Literal["hybrid", "full", "planned"] = "hybrid"):
    prior = memory.read(turn.conversation_id)
    state, changed = resolve(turn.question, None if turn.new_topic else prior)
    proposal = review = None
    action = "clarify" if state.clarification else "resolved"
    if not state.clarification and not turn.preview_only:
        request = Question(question=state.resolved)
        proposal = draft(request, mode) if mode != "hybrid" else draft(request)
        action = proposal.action
        if action == "query":
            review = guarded(proposal.sql, False, state.resolved, mode=="planned")
            if review["semantic"]["findings"]:
                action = "review"
        elif action == "clarify":
            state.clarification = proposal.message
    token = turn.conversation_id
    if action != "decline":
        token = memory.commit(token, prior, state)
    return dict(conversation_id=token, action=action, context=state, changed=changed,
                proposal=proposal, validation=review)


@app.post("/schema/retrieve")
def preview(question: Question, mode: Literal["hybrid", "full", "lexical", "ranked"] = "hybrid",
            k: int = Query(5, ge=1, le=12)):
    subset, trace = retrieve(question.question, read_catalog(), mode, k)
    return {"schema": context(subset), "retrieval": trace}


@app.get("/schema")
def schema(catalog: Catalog = Depends(read_catalog)) -> Catalog:
    return catalog


@app.get("/schema/paths")
def join_paths(source: str, target: str, limit: int = Query(5, ge=1, le=10),
               catalog: Catalog = Depends(read_catalog)):
    if source not in catalog.tables or target not in catalog.tables:
        raise HTTPException(404, "Unknown table")
    if source == target:
        raise HTTPException(422, "Choose two different tables")
    return routes(catalog, source, target, limit)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/dashboard")
def dashboard(period: Literal["2025", "H1 2025", "H2 2025"] = "2025"):
    try:
        return reports(engine, read_catalog(), period)
    except (Unavailable, Rejected):
        raise HTTPException(503, "Store reports unavailable") from None


@app.get("/evaluation")
def benchmarks():
    return evaluation()


def probe():
    with engine.connect() as connection:
        return dict(connection.execute(text("""
            SELECT true AS postgres,
                   EXISTS (SELECT FROM pg_extension WHERE extname = 'vector') AS vector,
                   current_setting('transaction_read_only') = 'on'
                     AND current_user = 'verity_reader' AS reader
        """)).mappings().one())


@app.get("/ready")
def ready(response: Response):
    try:
        checks = probe()
    except SQLAlchemyError:
        checks = {"postgres": False, "vector": None, "reader": None}
    if not all(checks.values()):
        response.status_code = 503
    return checks
