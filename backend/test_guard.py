import json
import os

import pytest
from fastapi.testclient import TestClient

import main
import execution
from catalog import Catalog, Table
from guard import Rejected, validate

table = Table(columns=[], indexes=[], primary_key=["id"])
catalog = Catalog(tables={"orders": table}, relationships=[])


@pytest.mark.parametrize("sql", [
    "", "SELECT 1", "DELETE FROM orders", "SELECT * FROM orders; SELECT 1",
    "SELECT * INTO archive FROM orders", "SELECT * FROM orders FOR UPDATE",
    "WITH x AS (DELETE FROM orders RETURNING *) SELECT * FROM x",
    "SELECT * FROM public.orders", "SELECT * FROM pg_catalog.pg_tables",
    "SELECT * FROM unknown", "SELECT now() FROM orders", "SELECT * FROM orders, orders b",
    "SELECT * FROM orders CROSS JOIN orders b", "SELECT * FROM orders WHERE id IN (SELECT id FROM hidden)",
    "SELECT * FROM orders WHERE id = (SELECT random())",
    "WITH RECURSIVE x AS (SELECT * FROM orders) SELECT * FROM x",
])
def test_block(sql):
    with pytest.raises(Rejected):
        validate(sql, catalog)


def test_cte():
    canonical, tables = validate("WITH x AS (SELECT id FROM orders) SELECT id FROM x;", catalog)
    assert tables == ["orders"] and "analytics.orders" in canonical


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Requires local store")
def test_replay():
    schema = main.read_catalog()
    directory = main.root / "evaluation"
    expected = json.loads((directory / "expected.json").read_text())
    actual = {}
    for case in json.loads((directory / "cases.json").read_text()):
        if case["action"] == "query":
            report = execution.run(main.engine, schema, case["sql"], execute=True)
            assert report["executed"], (case["id"], report["semantic"])
            actual[case["id"]] = report["rows"]
    assert actual == expected


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Requires local store")
def test_limits(monkeypatch):
    schema = main.read_catalog()
    def query(sql):
        return execution.run(main.engine, schema, sql, execute=True)
    result = query("select id from orders order by id")
    assert result["truncated"] and len(result["rows"]) == 200
    assert query("select count(*) from orders where status like 'comp%'")["rows"][0][0] > 0
    with pytest.raises(Rejected):
        query("select missing from orders")
    monkeypatch.setattr(execution, "MAX_COST", 0)
    with pytest.raises(Rejected, match="cost"):
        query("select count(*) from orders")


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Requires local store")
def test_api():
    client = TestClient(main.app)
    payload = {"sql": "select c.* from customers c limit 1"}
    preview = client.post("/sql/validate", json=payload).json()
    assert not preview["executed"] and "rows" not in preview
    answer = client.post("/sql/execute", json=payload).json()
    assert answer["columns"] == ["id", "joined"] and len(answer["rows"]) == 1
    for sql in ["select email from customers", "select body from reviews", "delete from orders"]:
        response = client.post("/sql/execute", json={"sql": sql})
        assert response.status_code == 422 and "psycopg" not in response.text


@pytest.mark.parametrize("op", ["BETWEEN", "NOT BETWEEN"])
def test_range_bounds(op):
    validate(f"SELECT id FROM orders WHERE id {op} 1 AND 3", catalog)
    with pytest.raises(Rejected):
        validate(f"SELECT id FROM orders WHERE id {op} 1 AND random()", catalog)


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Requires local store")
def test_examples():
    from agent import EXAMPLES
    schema = main.read_catalog()
    for required, _, sql in EXAMPLES:
        report = execution.run(main.engine, schema, sql, execute=True)
        assert report["executed"] and set(report["tables"]) == required
        if "2023" in sql:
            report = execution.run(main.engine, schema, sql.replace("2024", "2025").replace("2023", "2024"), execute=True)
        assert report["rows"]


def test_repair_once():
    from agent import Compact, Question, propose

    class Fake:
        def generate(self, messages):
            self.usage = {"input_tokens": 12, "output_tokens": 5}
            return Compact(action="query", answer="SELECT id FROM orders").expand()

    fake = Fake()
    reviews = []
    def reject(sql):
        reviews.append(sql)
        return ["FANOUT"]

    propose(Question(question="Order IDs"), catalog, fake, "full", reject)
    assert len(reviews) == 1 and fake.repairs == 1
    assert fake.usage == {"input_tokens": 24, "output_tokens": 10}
