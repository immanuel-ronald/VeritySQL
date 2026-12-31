from pathlib import Path

from fastapi import FastAPI, Response
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parents[1] / ".env", extra="ignore")
    pg_port: int = 55432
    reader_password: SecretStr | None = None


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
