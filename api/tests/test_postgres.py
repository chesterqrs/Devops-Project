import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text

from service.main import create_app

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def migrated_database():
    url_string = os.getenv("TEST_DATABASE_URL")
    if not url_string:
        pytest.skip("Set TEST_DATABASE_URL to run the PostgreSQL integration suite")

    url = make_url(url_string)
    schema = f"test_{uuid4().hex}"
    admin = create_engine(url)
    try:
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        test_url = url.update_query_dict({"options": f"-csearch_path={schema}"})
        with pytest.MonkeyPatch.context() as env:
            env.setenv("DATABASE_URL", test_url.render_as_string(hide_password=False))
            config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            command.upgrade(config, "head")
            command.upgrade(config, "head")
            yield
    finally:
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


def test_crud_persists_after_app_restart(migrated_database):
    with TestClient(create_app()) as client:
        assert client.get("/readyz").json() == {"status": "ready"}
        response = client.post("/tasks", json={"title": "Inspect the delivery pipeline"})
        assert response.status_code == 201
        task = response.json()
        assert task["completed"] is False

    task_path = f"/tasks/{task['id']}"
    with TestClient(create_app()) as client:
        assert client.get(task_path).json() == task
        assert task in client.get("/tasks").json()
        assert client.patch(f"{task_path}/toggle").json()["completed"] is True
        assert client.patch(f"{task_path}/toggle").json()["completed"] is False
        removed = client.delete(task_path)
        assert removed.status_code == 204
        assert removed.content == b""
        for response in (
            client.get(task_path),
            client.patch(f"{task_path}/toggle"),
            client.delete(task_path),
        ):
            assert response.status_code == 404
            assert response.json() == {"detail": "Task not found"}


def test_concurrent_creates_and_toggles(migrated_database):
    with TestClient(create_app()) as client, ThreadPoolExecutor(max_workers=4) as workers:
        created = list(
            workers.map(
                lambda index: client.post("/tasks", json={"title": f"task-{index}"}),
                range(8),
            )
        )
        assert all(response.status_code == 201 for response in created)
        identifiers = {response.json()["id"] for response in created}
        assert len(identifiers) == len(created)

        task_path = f"/tasks/{next(iter(identifiers))}"
        toggles = list(workers.map(lambda _: client.patch(f"{task_path}/toggle"), range(8)))
        assert all(response.status_code == 200 for response in toggles)
        assert client.get(task_path).json()["completed"] is False
