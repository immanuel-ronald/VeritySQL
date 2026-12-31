import os
from typing import Literal
from agent import context
from retrieval import retrieve
import httpx
from agent import ModelError, ModelSettings, Proposal, Provider, Question, propose
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from catalog import Catalog, discover, routes
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from execution import run, Unavailable
from guard import MAX_SQL, Rejected
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parents[1] / ".env", extra="ignore")
    pg_port: int = 55432
    reader_password: SecretStr | None = None


root = Path(__file__).resolve().parents[1]
if os.getenv("VERITY_STORE") == "local":
    # Explicit fixture selection must not mix in Compose credentials.
    from dotenv import dotenv_values

    local = dotenv_values(root / ".tools/store/.env")
    settings = Settings(_env_file=None, pg_port=int(local["PG_PORT"]),
                        reader_password=local["READER_PASSWORD"])
else:
    settings = Settings()
engine = create_engine(
    URL.create("postgresql+psycopg", username="verity_reader",
               password=settings.reader_password.get_secret_value() if settings.reader_password else None,
               host="127.0.0.1", port=settings.pg_port, database="veritysql"),
    connect_args={"connect_timeout": 3},
    pool_pre_ping=True,
    pool_timeout=3,
)
app = FastAPI(title="VeritySQL")
model_settings = ModelSettings()


class SQLRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sql: str = Field(min_length=1, max_length=MAX_SQL)


def guarded(sql: str, execute: bool):
    try:
        return run(engine, read_catalog(), sql, execute=execute)
    except Rejected as exc:
        raise HTTPException(422, str(exc)) from exc
    except Unavailable as exc:
        raise HTTPException(503, "Restricted database unavailable") from exc


@app.post("/sql/validate")
def check_sql(request: SQLRequest):
    return guarded(request.sql, False)


@app.post("/sql/execute")
def execute_sql(request: SQLRequest):
    return guarded(request.sql, True)


@app.post("/agent/propose", summary="Draft unverified SQL without executing it")
def draft(question: Question, mode: Literal["hybrid", "full"] = "hybrid") -> Proposal:
    try:
        with httpx.Client(timeout=60, trust_env=False) as client:
            provider = Provider(model_settings, client)
            return propose(question, read_catalog(), provider, mode)
    except ModelError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


def read_catalog() -> Catalog:
    try:
        return discover(engine)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Schema discovery unavailable") from exc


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
