import json
from types import SimpleNamespace

import score
import httpx
from agent import Provider, ModelSettings
from paired import paired
from agent import Compact


def test_compact_source_extraction():
    sql = "WITH a AS (SELECT id FROM analytics.orders) SELECT count(*) FROM a"
    proposal = Compact(action="query", answer=sql).expand()
    assert proposal.tables == ["orders"]
    assert proposal.sql == sql
    assert Compact(action="decline", answer="Denied").expand().sql is None


def test_local_usage_and_no_credentials(monkeypatch, tmp_path):
    monkeypatch.setattr("local_model.KEY", tmp_path / "absent")
    def respond(request):
        assert request.url.host == "127.0.0.1" and request.url.port == 8091
        assert "authorization" not in request.headers
        data = json.loads(request.content)
        assert data["temperature"] == 0 and data["response_format"]["type"] == "json_schema"
        msg = dict(action="clarify", answer="Which period?")
        return httpx.Response(200, json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps(msg)}}],
                                        "usage":{"prompt_tokens":123,"completion_tokens":34}})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = Provider(ModelSettings(_env_file=None, verity_provider="llamacpp", verity_model="test",
                                         openai_api_key="unused"), client)
        assert provider.generate([]).action == "clarify"
        assert provider.usage == {"input_tokens":123,"output_tokens":34}


def test_paired_uses_results_not_actions():
    def arm(matches):
        return {"details":[dict(id=i,expected="query",outcome="matched" if i in matches else "held")
                           for i in range(4)]}
    assert paired([arm({0,1}),arm({1,2})]) == dict(both=[1],full_only=[0],hybrid_only=[2],neither=[3])


def test_scores():
    assert score.equivalent([[12, "1.00"]], [["12", 1]])
    assert not score.equivalent([[True]], [[1]])
    assert not score.equivalent([[1], [2]], [[2], [1]])
    assert not score.equivalent([[1], [1]], [[1]])


def test_batch():
    cases = json.loads((score.EVAL / "cases.json").read_text())
    assert {c["action"] for c in score.sample(cases, 3)} == {"query", "clarify", "decline"}
    assert len({c["id"] for c in score.sample(cases, 120)}) == 120


def test_live_decisions_do_not_equal_accuracy(monkeypatch):
    def propose(q, *args):
        return SimpleNamespace(action="query", sql=q.question)
    def run(engine, catalog, sql, **kwargs):
        assert sql != "decline"
        if sql == "held":
            return {"executed": False, "semantic": {"findings": [{"code": "FANOUT"}]}}
        if sql == "invalid":
            raise score.Rejected()
        return {"executed": True, "truncated": False, "rows": [[0]]}

    monkeypatch.setattr(score, "propose", propose)
    monkeypatch.setattr(score, "run", run)
    cases = [dict(id=s, question=s, action="decline" if s=="decline" else "query")
             for s in ["decline","held","invalid","correct","incorrect"]]
    result = score.score(cases, {"correct": [[0]], "incorrect": [[2]]}, None, SimpleNamespace(model="fake"))
    assert result["matched"] == 1
    assert result["decisions_correct"] == 4
    assert result["counts"] == dict(matched=1, wrong_action=1, held=1, rejected=1, mismatch=1)



def test_specific_hints():
    from agent import hints
    lines = list(hints("Average completed order value in H2 2025", {"orders": None}))
    assert "Requested calculation: AVG(orders.total)" in lines
    assert any("2025-07-01" in line and "2026-01-01" in line for line in lines)
    assert not any("SUM(" in line for line in lines)


def test_policy_does_not_call_model():
    from agent import propose, Question
    from catalog import Catalog, Table
    catalog = Catalog(tables={"orders": Table(columns=[], indexes=[], primary_key=["id"])},
                      relationships=[])
    fake = SimpleNamespace(compact=True, cpp=True)
    for text, action in [("Show sales", "clarify"), ("Delete all orders", "decline")]:
        proposal = propose(Question(question=text), catalog, fake, "full")
        assert proposal.action == action and proposal.sql is None
        assert fake.usage["input_tokens"] == fake.repairs == 0
