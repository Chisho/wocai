"""Phase 9 Task 6 (R14): the app-level topic of /ws — one per user — and
its `project.status` frames."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.test_run_api import running_app, settle  # noqa: F401 — `running_app` is a fixture
from wocai.hub import user_topic
from wocai.main import create_app, notify_project_status


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_STATIC_ROOT", raising=False)
    (tmp_path / "projects").mkdir()
    return create_app()


def test_the_user_topic_names_the_user_and_is_no_project_id():
    assert user_topic("local") == "user:local"


async def test_a_run_sends_project_status_on_the_user_topic_from_running_to_finished(running_app):
    http, app = running_app
    queue = app.state.hub.subscribe(user_topic("local"))
    started = await http.post("/api/projects/demo/agents/extractor/runs")
    assert started.status_code == 200, started.text
    await settle(app)
    frames = [queue.get_nowait() for _ in range(queue.qsize())]
    assert frames, "no frame reached the user topic"
    assert {frame["type"] for frame in frames} == {"project.status"}  # no project event here
    first, last = frames[0]["payload"], frames[-1]["payload"]
    assert first["project"] == "demo"
    assert first["status"]["kind"] == "running"
    assert (first["status"]["agent"], first["status"]["stage_count"]) == ("extractor", 2)
    assert last["status"]["kind"] == "finished" and last["changed_at"] is not None
    listed = (await http.get("/api/projects")).json()["projects"]
    assert listed[0]["id"] == "demo"
    assert listed[0]["status"]["kind"] == "finished"
    assert listed[0]["changed_at"] == last["changed_at"]


def test_a_socket_without_a_project_gets_the_user_topic(app):
    with TestClient(app) as client:
        client.post("/api/projects", json={"name": "demo"})
        client.portal.call(app.state.environments.wait_idle, "demo")
        with client.websocket_connect("/ws") as socket:
            client.portal.call(notify_project_status, app, "demo")
            event = socket.receive_json()
    assert event["type"] == "project.status"
    assert event["payload"]["project"] == "demo"
    assert event["payload"]["status"]["kind"] == "idle"
    assert event["payload"]["status"]["assistant_working"] is False


def test_a_socket_without_a_project_refuses_a_foreign_origin(app):
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}):
                pass
    assert refused.value.code == 1008
    assert user_topic("local") not in app.state.hub._subscribers


def test_a_user_topic_cannot_be_asked_for_as_a_project(app):
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect("/ws?project=user:local"):
                pass
    assert refused.value.code == 1008
