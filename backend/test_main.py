import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

import main

client = TestClient(main.app)


@pytest.mark.parametrize("vector,reader,status", [(True, True, 200), (False, True, 503), (True, False, 503)])
def test_ready(monkeypatch, vector, reader, status):
    checks = dict(postgres=True, vector=vector, reader=reader)
    monkeypatch.setattr(main, "probe", lambda: checks)
    response = client.get("/ready")
    assert response.status_code == status
    assert response.json() == checks


def test_offline(monkeypatch):
    def fail():
        raise SQLAlchemyError("sensitive data")

    monkeypatch.setattr(main, "probe", fail)
    assert client.get("/health").status_code == 200
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == dict(postgres=False, vector=None, reader=None)
