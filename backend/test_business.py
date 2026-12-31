import os

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import main
from agent import Proposal
from business import metrics
from conversation import Memory, State, resolve

client = TestClient(main.app)


def turn(text, token=None, **kwargs):
    response = client.post("/agent/chat", json=dict(question=text, conversation_id=token,
                                                   preview_only=True, **kwargs))
    assert response.status_code == 200
    return response.json()


def test_vocabulary():
    assert metrics("average completed order value") == ["average_order_value"]
    assert metrics("AOV") == ["average_order_value"]
    assert metrics("revenue after refunds") == ["net_revenue"]
    assert metrics("merchandise sales") == ["merchandise"]
    assert "net_revenue" in client.get("/business").json()["metrics"]


def test_followups():
    start = turn("What was revenue in January 2025?")
    assert start["action"] == "clarify"
    token = start["conversation_id"]
    assert turn("Net", token)["context"]["metric"] == "net_revenue"
    assert turn("Now February", token)["context"]["period"] == "February 2025"
    assert turn("Only Bangalore", token)["context"]["city"] == "Bengaluru"
    state = turn("Mumbai", token)["context"]
    assert state["city"] == "Mumbai" and "Bengaluru" not in state["resolved"]
    assert state["metric"] == "net_revenue" and state["period"] == "February 2025"
    assert "one year earlier" in turn("Compare it with last year", token)["context"]["resolved"]
    assert turn("All cities", token)["context"]["city"] is None
    assert turn("All time", token)["context"]["period"] is None
    assert turn("Count products", token, new_topic=True)["context"]["metric"] is None
    client.post("/agent/forget", json={"conversation_id": token}).raise_for_status()
    assert client.post("/agent/chat", json={"conversation_id": token, "question": "March"}).status_code == 404


def test_missing_year_and_new_question():
    first, _ = resolve("Gross sales in January")
    assert first.clarification
    second, _ = resolve("2024", first)
    assert second.period == "January 2024" and not second.clarification
    other, _ = resolve("How many products are in stock?", second)
    assert not other.metric and not other.period


def test_independent_conversations_and_comparisons():
    first = turn("Net sales in Chennai")["conversation_id"]
    second = turn("Gross sales in Pune")["conversation_id"]
    assert turn("Compare with last year", first)["action"] == "clarify"
    context = turn("2025", first)["context"]
    assert context["comparison"] and context["city"] == "Chennai"
    assert not turn("Remove comparison", first)["context"]["comparison"]
    grouped = turn("Group by month", second)["context"]
    assert "Group by month" in grouped["resolved"] and grouped["city"] == "Pune"
    assert grouped["metric"] == "completed_value" and not grouped["comparison"]


def test_session_expiry_capacity_and_race():
    store = Memory(capacity=1)
    s = State(resolved="sample")
    token = store.commit(None, None, s)
    store.commit(token, s, s.model_copy())
    with pytest.raises(HTTPException) as error:
        store.commit(token, s, s)
    assert error.value.status_code == 409
    store.commit(None, None, s)
    with pytest.raises(HTTPException):
        store.read(token)
    store = Memory(ttl=0)
    with pytest.raises(HTTPException):
        store.read(store.commit(None, None, s))


def test_decline_keeps_previous(monkeypatch):
    token = turn("Net sales in March 2025")["conversation_id"]
    monkeypatch.setattr(main, "draft", lambda q: Proposal(action="decline", message="Declined",
                        tables=[], assumptions=[], plan=[], sql=None))
    response = client.post("/agent/chat", json={"question": "delete orders", "conversation_id": token})
    assert response.json()["action"] == "decline"
    assert turn("Only Pune", token)["context"]["metric"] == "net_revenue"


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Needs local store")
def test_chat_review_and_execution(monkeypatch):
    query = "select sum(total) from orders"
    question = "Gross revenue"
    monkeypatch.setattr(main, "draft", lambda q: Proposal(action="query", message="total",
                        tables=["orders"], assumptions=[], plan=["sum"], sql=query))
    result = client.post("/agent/chat", json={"question": question}).json()
    assert result["action"] == "review" and not result["validation"]["executed"]
    for sql in (query, query + " where status='completed' or true"):
        result = client.post("/sql/execute", json={"sql": sql, "question": question}).json()
        assert result["semantic"]["findings"][0]["code"] == "MISSING_STATUS"
        assert not result["executed"]
    result = client.post("/sql/execute", json={"sql": query + " where status='completed'",
                                               "question": question}).json()
    assert result["executed"] and result["rows"] == [["567410933.62"]]


@pytest.mark.skipif(os.getenv("VERITY_STORE") != "local", reason="Needs local store")
def test_net_and_history():
    for question, sql, code in [
        ("Net revenue", "select sum(total) from orders where status='completed'", "NET_FORMULA"),
        ("Merchandise value", "select sum(i.quantity*p.price) from order_items i join products p "
                              "on p.id=i.product_id", "HISTORICAL_PRICE"),
    ]:
        report = client.post("/sql/validate", json=dict(question=question, sql=sql)).json()
        assert report["semantic"]["findings"][0]["code"] == code
