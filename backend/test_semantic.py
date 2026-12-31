import json
import os

import pytest
from fastapi.testclient import TestClient

import main
from catalog import Catalog, Column, Relationship, Table
from execution import run
from semantic import check_rows, verify


def codes(sql):
    def table(names):
        return Table(columns=[Column(name=n, type="int", nullable=False) for n in names],
                     primary_key=["id"], indexes=[])

    catalog = Catalog(tables={"orders": table(["id", "total"]),
                              "items": table(["id", "order_id", "quantity"])},
                      relationships=[Relationship(constraint="fk", child="items", parent="orders",
                                                  child_columns=["order_id"], parent_columns=["id"],
                                                  one_to_one=False, nullable=False)])
    return {i["code"] for i in verify(sql, catalog)["findings"]}


@pytest.mark.parametrize("expression", ["sum(o.total)", "avg(total)", "count(o.id)", "count(*)"])
def test_parent_repetition(expression):
    assert "FANOUT" in codes(f"select {expression} from orders o join items i on o.id=i.order_id")


@pytest.mark.parametrize("expression", ["sum(i.quantity)", "count(distinct o.id)", "max(o.total)"])
def test_child_grain_and_invariant_metrics(expression):
    assert not codes(f"select {expression} from orders o join items i on o.id=i.order_id")


def test_alias_and_grouped_cte():
    assert not codes("with t as (select order_id as k, sum(quantity) n from items group by order_id) "
                     "select sum(o.total) from orders o join t on t.k=o.id")
    assert "FANOUT" in codes("with t as (select order_id as k from items) "
                             "select sum(o.total) from orders o join t on t.k=o.id")


def test_result_notes():
    assert check_rows(dict(rows=[], truncated=False))
    assert check_rows(dict(rows=[[None]], truncated=False))
    assert check_rows(dict(rows=[[1]], truncated=True))
    assert not check_rows(dict(rows=[[0]], truncated=False))


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Requires Phase 2 store")
def test_semantic_pairs():
    catalog = main.read_catalog()
    cases = json.loads((main.root / "evaluation/semantic_cases.json").read_text())
    for case in cases:
        assert not run(main.engine, catalog, case["correct"])["semantic"]["findings"], case["id"]
        if case["expected"] != "INTENT":
            result = run(main.engine, catalog, case["flawed"], execute=True)
            assert not result["executed"] and "rows" not in result
            assert case["expected"] in {f["code"] for f in result["semantic"]["findings"]}


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Requires Phase 2 store")
def test_semantic_api():
    client = TestClient(main.app)
    data = {"sql": "select sum(o.total) from orders o join order_items i on o.id=i.order_id"}
    for path in ["/sql/validate", "/sql/execute"]:
        response = client.post(path, json=data)
        assert response.status_code == 200
        report = response.json()
        assert not report["executed"] and report["semantic"]["status"] == "review"
        assert "rows" not in report
    response = client.post("/sql/execute", json={"sql": "select sum(total) from orders where false"})
    assert response.json()["result_notes"]
