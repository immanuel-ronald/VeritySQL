import json
import os

import pytest
from fastapi.testclient import TestClient

import main
import retrieval
from agent import Proposal, Question, propose
from catalog import Catalog, Column, Relationship, Table


def sample():
    table = Table(columns=[Column(name="id", type="INTEGER", nullable=False)],
                  primary_key=["id"], indexes=[])
    links = [Relationship(constraint=a+b, child=a, parent=b, child_columns=["id"],
                          parent_columns=["id"], one_to_one=False, nullable=False)
             for a, b in [("start", "east"), ("start", "west"), ("east", "end"), ("west", "end")]]
    return Catalog(tables={name: table for name in ("start", "east", "west", "end", "other", "extra")},
                   relationships=links)


def test_equal_paths_and_isolated():
    assert retrieval.connect(sample(), ["start", "end", "extra"]) == {
        "start", "east", "west", "end", "extra"}


def test_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(retrieval, "MODEL", tmp_path)
    subset, trace = retrieval.retrieve("start", sample())
    assert trace["reason"] == "missing_model" and len(subset.tables) == 6


def test_wide_table():
    catalog = sample()
    table = catalog.tables["start"]
    table.columns.extend(Column(name=f"field{i}", type="TEXT", nullable=True) for i in range(20))
    table.columns.append(Column(name="weight", type="INTEGER", nullable=False))
    subset, _ = retrieval.retrieve("start weight", catalog, "lexical", 1)
    assert [c.name for c in subset.tables["start"].columns] == ["id", "weight"]
    assert len(table.columns) == 22


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local" or
                    not (retrieval.MODEL / "model.safetensors").exists(), reason="Requires local assets")
def test_live_retrieval(monkeypatch):
    catalog = main.read_catalog()
    monkeypatch.setattr(main, "read_catalog", lambda: catalog)
    question = Question(question="Show net revenue after refunds for completed orders")
    response = TestClient(main.app).post("/schema/retrieve", json=question.model_dump())
    payload = response.json()
    assert payload["retrieval"]["mode"] == "hybrid"
    assert {"orders", "payments", "refunds"} <= payload["schema"]["tables"].keys()
    assert len(payload["schema"]["tables"]) < len(catalog.tables)
    assert "email" not in response.text and "body" not in response.text

    class Fake:
        def generate(self, messages):
            assert json.loads(messages[1]["content"])["schema"] == payload["schema"]
            return Proposal(action="clarify", message="What period?", tables=[], plan=[], assumptions=[], sql=None)

    propose(question, catalog, Fake())
