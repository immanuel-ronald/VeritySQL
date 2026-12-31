"""Local fixture management. Run from the project root."""
from pathlib import Path
import os
import secrets
import subprocess
import sys

import psycopg
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".tools" / "store"
DATA = LOCAL / "data"
BIN = Path(os.environ.get("PG_BIN", r"C:\Program Files\PostgreSQL\17\bin"))
ENV = LOCAL / ".env"


def run(program, *args):
    subprocess.run([str(BIN / program), *args], check=True)


def connect(admin=False, compose=False, database="veritysql"):
    env = dotenv_values(ROOT / ".env" if compose else ENV)
    return psycopg.connect(host="127.0.0.1", port=int(env.get("PG_PORT", 55432)),
                           dbname=database, user="postgres" if admin else "verity_reader",
                           password=env["POSTGRES_PASSWORD" if admin else "READER_PASSWORD"],
                           connect_timeout=4, autocommit=True)


def start():
    run("pg_ctl", "-D", DATA, "-l", LOCAL / "server.log", "-w", "start")


def init():
    LOCAL.mkdir(parents=True, exist_ok=False)
    password = secrets.token_hex(24)
    reader = secrets.token_hex(24)
    ENV.write_text(f"POSTGRES_PASSWORD={password}\nREADER_PASSWORD={reader}\nPG_PORT=55489\n")
    pw = LOCAL / "bootstrap"
    pw.write_text(password)
    try:
        run("initdb", "-D", DATA, "-U", "postgres", "-A", "scram-sha-256",
            "--pwfile", pw, "-E", "UTF8", "--locale=C")
    finally:
        pw.unlink()
    with (DATA / "postgresql.conf").open("a") as f:
        f.write("\nport=55489\nlisten_addresses='127.0.0.1'\n")
    start()
    with connect(True, database="postgres") as db:
        db.execute("CREATE DATABASE veritysql")
    with connect(True) as db:
        sql = (ROOT / "db/init.sql").read_text()
        sql = "\n".join(line for line in sql.splitlines() if not line.startswith(("CREATE EXTENSION", "\\getenv")))
        db.execute(sql.replace(":'reader_password'", psycopg.sql.Literal(reader).as_string(db)))


def seed(compose=False):
    with connect(True, compose) as db:
        with db.transaction():
            db.execute((ROOT / "db/store.sql").read_text())
        analyze(db)
        print("Loaded", db.execute("SELECT count(*) FROM analytics.order_items").fetchone()[0], "items")


def analyze(db):
    for (table,) in db.execute("select tablename from pg_tables where schemaname='analytics'"):
        db.execute(psycopg.sql.SQL("ANALYZE analytics.{}").format(psycopg.sql.Identifier(table)))


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["init"]:
            init()
            seed()
        case ["start"]:
            start()
        case ["stop"]:
            run("pg_ctl", "-D", DATA, "-m", "fast", "-w", "stop")
        case ["seed"]:
            seed()
        case ["seed", "--compose"]:
            seed(True)
        case _:
            raise SystemExit("Use init, start, stop, seed or seed --compose")
