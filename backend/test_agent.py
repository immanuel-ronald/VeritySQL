import io
import json
import os

import httpx
import pytest
from fastapi.testclient import TestClient

import main
from agent import ModelError, ModelSettings, Proposal, Provider, Question, propose
from benchmark import benchmark
from catalog import Catalog, Column, Table

schema = Catalog(tables={"orders": Table(columns=[
    Column(name="id", type="INTEGER", nullable=False, comment="private comment")
], primary_key=["id"], indexes=[])}, relationships=[])
draft = dict(action="query", message="Order count", tables=["orders"], plan=["Count orders"],
             assumptions=[], sql="SELECT COUNT(*) FROM analytics.orders")


def settings(provider="openai"):
    return ModelSettings(_env_file=None, verity_provider=provider, verity_model="test",
                         openai_api_key="fake-key")


@pytest.mark.parametrize("name", ["openai", "ollama"])
def test_adapter(name):
    def respond(request):
        body = json.loads(request.content)
        assert "private comment" not in request.content.decode()
        assert '"orders"' in body["messages"][1]["content"]
        message = {"content": json.dumps(draft)}
        if name == "ollama":
            assert "authorization" not in request.headers
            assert body["format"]["type"] == "object"
            return httpx.Response(200, json={"message": message})
        assert body["response_format"]["json_schema"]["strict"]
        return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = propose(Question(question="Count orders"), schema, Provider(settings(name), client))
        assert result.sql == draft["sql"]


@pytest.mark.parametrize("status,expected", [(200, 502), (429, 429), (401, 502)])
def test_errors(status, expected):
    transport = httpx.MockTransport(lambda r: httpx.Response(status, text="private error"))
    with httpx.Client(transport=transport) as client, pytest.raises(ModelError) as error:
        Provider(settings(), client).generate([])
    assert error.value.status == expected
    assert "private" not in str(error.value)


def test_decline_cannot_have_sql():
    with pytest.raises(ValueError):
        Proposal(**{**draft, "action": "decline"})


def test_api(monkeypatch):
    monkeypatch.setattr(main, "read_catalog", lambda: schema)
    monkeypatch.setattr(main, "model_settings", settings())
    monkeypatch.setattr(Provider, "generate", lambda *_: Proposal(**draft))
    client = TestClient(main.app)
    assert client.post("/agent/propose", json={"question": "  "}).status_code == 422
    assert client.post("/agent/propose", json={"question": "Count orders"}).json() == draft
    monkeypatch.setattr(Provider, "generate", lambda *_: Proposal(**{**draft, "tables": ["fake"]}))
    assert client.post("/agent/propose", json={"question": "Count orders"}).status_code == 502
    monkeypatch.setattr(main, "model_settings", ModelSettings(_env_file=None, verity_provider="openai",
                                                            openai_api_key=None))
    assert client.post("/agent/propose", json={"question": "Count orders"}).status_code == 503


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Requires local store")
def test_benchmark_with_fixture(monkeypatch):
    catalog = main.read_catalog()
    cases = json.loads((main.root / "evaluation/cases.json").read_text())

    def fake(self, messages):
        payload = json.loads(messages[1]["content"])
        assert set(payload) == {"question", "schema"}
        assert len(payload["schema"]["foreign_keys"]) == 16
        return Proposal(**draft)

    monkeypatch.setattr(Provider, "generate", fake)
    with httpx.Client() as client:
        output = io.StringIO()
        scores = benchmark(cases, catalog, Provider(settings(), client), output)
        assert scores == {"query": (104, 104), "clarify": (0, 8), "decline": (0, 8)}
        assert len(output.getvalue().splitlines()) == 120
