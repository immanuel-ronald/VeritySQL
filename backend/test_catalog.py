import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

import main
from catalog import Catalog, Index, Relationship, Table, routes

client = TestClient(main.app)


def test_partial_index_is_not_a_key():
    table = Table(columns=[], primary_key=[], indexes=[
        Index(name="idx", columns=["id"], unique=True, partial=True)])
    assert not table.unique(["id"])


def test_parallel_and_disconnected():
    table = Table(columns=[], primary_key=[], indexes=[])
    catalog = Catalog(tables=dict(a=table, b=table, c=table), relationships=[
        Relationship(constraint=k, child="a", parent="b", child_columns=[k],
                     parent_columns=["id"], one_to_one=False, nullable=False)
        for k in ["billing", "shipping"]
    ])
    result = routes(catalog, "a", "b", 1)
    assert result["multiple_routes"] and result["truncated"]
    assert len(result["paths"]) == 1
    assert not routes(catalog, "a", "c")["paths"]


def test_unavailable(monkeypatch):
    def fail(engine):
        raise SQLAlchemyError("private details")

    monkeypatch.setattr(main, "discover", fail)
    response = client.get("/schema")
    assert response.status_code == 503
    assert "private" not in response.text


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Requires running Phase 2 fixture")
def test_store():
    response = client.get("/schema")
    assert response.status_code == 200, response.text
    catalog = Catalog.model_validate(response.json())
    print(len(catalog.tables), "tables,", sum(len(t.columns) for t in catalog.tables.values()),
          "columns,", len(catalog.relationships), "foreign keys")
    assert len(catalog.tables) == 15
    assert len(catalog.relationships) == 16
    assert catalog.tables["orders"].primary_key == ["id"]
    assert any(i.columns == ["placed"] for i in catalog.tables["orders"].indexes)
    assert any(f.child == "reviews" and f.one_to_one for f in catalog.relationships)
    assert any(f.parent == "employees" and f.nullable for f in catalog.relationships)

    def paths(a, b):
        return client.get("/schema/paths", params={"source": a, "target": b})

    regional = paths("orders", "regions").json()
    assert {p[0]["target"] for p in regional["paths"] if len(p) == 2} == {"addresses", "employees"}
    assert paths("addresses", "orders").json()["paths"][0][0]["columns"] == [
        ["customer_id", "customer_id"], ["id", "address_id"]]
    assert paths("orders", "customers").json()["multiple_routes"]
    assert paths("orders", "order_items").json()["paths"][0][0]["may_multiply_rows"]
    assert not paths("products", "inventory").json()["paths"][0][0]["may_multiply_rows"]
    assert paths("orders", "unknown").status_code == 404
    assert paths("orders", "orders").status_code == 422
