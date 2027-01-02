"""Preflight and execution share the same transaction and SQL policy."""
import json
from decimal import Decimal

from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from guard import Rejected, require, validate
from semantic import check_rows, verify
from business import check_metric

MAX_COST = 250_000
MAX_ROWS = 200
MAX_BYTES = 512_000


class Unavailable(Exception):
    pass


def scalar(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def run(engine, catalog, sql, *, execute=False, question=None, planned=False):
    canonical, tables = validate(sql, catalog)
    try:
        with engine.connect() as db, db.begin():
            raw = db.exec_driver_sql
            raw("SET TRANSACTION READ ONLY")
            raw("SET LOCAL search_path = pg_catalog, pg_temp")
            raw("SET LOCAL statement_timeout = '5s'")
            raw("SET LOCAL lock_timeout = '1s'")
            raw("SET LOCAL standard_conforming_strings = on")
            safe = raw("""SELECT current_user='verity_reader' AND session_user=current_user
                       AND current_setting('transaction_read_only')='on'
                       AND NOT (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls)
                       FROM pg_roles WHERE rolname=current_user""").scalar()
            if not safe:
                raise Unavailable("Restricted reader required")
            # Psycopg's driver SQL treats percent characters as placeholders.
            statement = canonical.replace("%", "%%")
            plan = raw("EXPLAIN (FORMAT JSON, VERBOSE) " + statement).scalar_one()[0]["Plan"]
            cost = plan["Total Cost"]
            require(cost <= MAX_COST, "Estimated query cost exceeds limit")
            pending = [plan]
            while pending:
                step = pending.pop()
                require(step.get("Schema", "analytics") == "analytics", "Unexpected relation")
                pending.extend(step.get("Plans", []))
            semantic = verify(canonical, catalog)
            if question:
                keys, issues = check_metric(canonical, question, catalog)
                if planned:
                    from planner import checks
                    issues.extend(checks(canonical, question, catalog))
                semantic["metrics"] = keys
                semantic["findings"].extend(issues)
                if issues:
                    semantic["status"] = "review"
            report = dict(sql=canonical, tables=tables, estimated_cost=cost, executed=False,
                          semantic=semantic)
            if semantic["findings"]:
                return report
            if execute:
                result = raw(f"SELECT * FROM ({statement}) AS verified_result LIMIT {MAX_ROWS + 1}")
                rows = result.fetchall()
                report.update(executed=True, columns=list(result.keys()), truncated=len(rows) > MAX_ROWS,
                              rows=[[scalar(v) for v in row] for row in rows[:MAX_ROWS]])
                report["result_notes"] = check_rows(report)
                require(len(json.dumps(report, default=str)) <= MAX_BYTES, "Result too large")
            return report
    except DBAPIError as exc:
        code = getattr(exc.orig, "sqlstate", "") or ""
        if code in ("57014", "55P03"):
            raise Rejected("Query exceeded time or lock limit") from None
        if code.startswith(("42", "22", "54", "0A", "21")):
            raise Rejected("PostgreSQL rejected query or data expression") from None
        raise Unavailable("Database unavailable") from None
    except SQLAlchemyError:
        raise Unavailable("Database unavailable") from None


def reviewer(engine, catalog, question, planned=False):
    """Return only guard feedback. Never expose database rows or driver errors."""
    def review(sql):
        try:
            report = run(engine, catalog, sql, execute=False, question=question, planned=planned)
        except Rejected as exc:
            return str(exc) or "Invalid SQL"
        return [issue["detail"] if issue["code"]=="PLAN_MISMATCH" else issue["code"] for issue in report["semantic"]["findings"]]
    return review
