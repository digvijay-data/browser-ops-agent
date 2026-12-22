import time

import httpx
import pytest

from opsagent.console_api import console_app
from opsagent.server import LocalServer

HEAD = {"x-opsagent": "console"}


@pytest.fixture(scope="module")
def console(tmp_path_factory):
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = console_app(f"http://127.0.0.1:{port}", tmp_path_factory.mktemp("home"))
    with LocalServer(app, port) as server, httpx.Client(base_url=server.url, headers=HEAD) as client:
        yield client


def wait(client, run_id, until):
    for _ in range(300):
        state = client.get(f"/api/runs/{run_id}").json()
        if until(state):
            return state
        time.sleep(0.1)
    raise AssertionError(state)


def test_run_waits_for_the_operator_then_submits(console):
    run = console.post("/api/runs", json={"workflow": "file_delivery_claim", "layout": "v3"}).json()["id"]
    state = wait(console, run, lambda s: s["pending"])
    request = state["pending"]
    assert request["kind"] == "approve" and not state["result"]
    assert console.get(f"/api/runs/{run}/pictures/{request['picture']}").headers["content-type"] == "image/jpeg"
    assert console.post(f"/api/runs/{run}/answer", json={"request": 99, "answer": {"approved": True}}).status_code == 409
    assert console.post(f"/api/runs/{run}/answer", json={"request": request["id"], "answer": {"approved": True}}).status_code == 200
    done = wait(console, run, lambda s: s["result"])
    assert done["result"]["status"] == "done" and done["result"]["reference"].startswith("CLM-")
    assert console.get("/api/audit").json()["broken_at"] is None


def test_answers_need_the_console_header(console):
    assert console.post("/api/runs", json={"workflow": "pay_vendor"}, headers={"x-opsagent": ""}).status_code == 403


def test_password(tmp_path):
    from fastapi.testclient import TestClient

    client = TestClient(console_app("http://x", tmp_path, password="s3cret"))
    assert client.get("/api/catalog").status_code == 401
    assert client.get("/api/catalog", auth=("ops", "wrong")).status_code == 401
    assert client.get("/api/catalog", auth=("ops", "s3cret")).status_code == 200
