#!/usr/bin/env python3
"""Create, update and delete one smoke-test task against a running deployment."""

import json
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

root = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080").rstrip("/")


def request(path, method="GET", payload=None, expected=200):
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(root + path, method=method, data=data)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        response = urlopen(req, timeout=8)
    except HTTPError as error:
        response = error
    with response:
        body = response.read()
        assert response.status == expected, (method, path, response.status, body[:500])
        if body and response.headers.get_content_type() == "application/json":
            return json.loads(body)
        return body


def main():
    assert request("/health") == {"status": "ok"}
    assert request("/readyz") == {"status": "ready"}
    assert b"Taskflow" in request("/")
    title = f"smoke-{uuid4().hex}"
    task = request("/tasks", "POST", {"title": title}, expected=201)
    path = f"/tasks/{task['id']}"
    try:
        assert task["title"] == title
        assert request(path) == task
        assert request(f"{path}/toggle", "PATCH")["completed"] is True
        assert any(row["id"] == task["id"] for row in request("/tasks"))
    finally:
        request(path, "DELETE", expected=204)
    request(path, expected=404)
    metrics = request("/metrics")
    assert b"taskflow_http_requests_total" in metrics
    assert b"taskflow_http_request_duration_seconds_bucket" in metrics
    assert b"taskflow_ready 1" in metrics
    print(f"PASS: UI, liveness, readiness, PostgreSQL-backed CRUD and metrics at {root}")


if __name__ == "__main__":
    main()
