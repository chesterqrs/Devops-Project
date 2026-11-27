from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from service.main import create_app, get_session


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("POSTGRES_PASSWORD", "unit-test")
    with TestClient(create_app(), raise_server_exceptions=False) as http:
        yield http


def test_health_and_existing_web_interface(client):
    assert client.get("/health").json() == {"status": "ok"}
    response = client.get("/")
    assert response.status_code == 200
    assert "Taskflow" in response.text


def test_unchanged_payload_validation(client):
    assert client.post("/tasks", json={}).status_code == 422


def test_metrics_use_route_templates(client):
    client.get("/tasks/not-an-integer")
    client.get("/this-path-does-not-exist")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert 'route="/tasks/{task_id}",status="422"' in response.text
    assert 'route="unmatched",status="404"' in response.text
    assert "# TYPE taskflow_http_request_duration_seconds histogram" in response.text
    assert "not-an-integer" not in response.text
    assert "this-path-does-not-exist" not in response.text


def test_dependency_failure_is_not_a_liveness_failure(client):
    unavailable = Mock()
    error = OperationalError("SELECT", {}, Exception("test password"))
    unavailable.execute.side_effect = error
    unavailable.get.side_effect = error
    client.app.dependency_overrides[get_session] = lambda: unavailable
    assert client.get("/health").status_code == 200
    readiness = client.get("/readyz")
    assert readiness.status_code == 503
    assert readiness.json() == {"status": "not_ready"}
    task = client.get("/tasks/1")
    assert task.status_code == 503
    assert task.json() == {"detail": "Database unavailable"}
