"""The environment routes, the script-run route and the environment events
(Phase 8C), through the real HTTP and WebSocket layers, against the session
worker and the local wheels: no network, no token."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from wocai.main import create_app
from wocai.store.commands import Author

USER = Author(kind="user", id="local")
PROJECT = "demo"


def _roots(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir(exist_ok=True)
    (tmp_path / "config").mkdir(exist_ok=True)


@pytest.fixture
async def app(tmp_path: Path, monkeypatch):
    _roots(tmp_path, monkeypatch)
    app = create_app()
    yield app
    await _settle(app)


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http


@pytest.fixture
async def project(client, app) -> str:
    """A project whose create sync has ended: the environment is ready."""
    assert (await client.post("/api/projects", json={"name": PROJECT})).status_code == 200
    await app.state.environments.wait_idle(PROJECT)
    return PROJECT


async def _settle(app) -> None:
    for name in list(app.state.environments._live):
        await app.state.environments.wait_idle(name)
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


async def test_creating_a_project_starts_a_sync_that_reaches_ready(client, app):
    response = await client.post("/api/projects", json={"name": "envp"})
    assert response.status_code == 200
    # The answer does not wait for the sync.
    assert app.state.environments.live_mode("envp") == "sync"
    await app.state.environments.wait_idle("envp")
    view = (await client.get("/api/projects/envp/environment")).json()
    assert view["state"] == "ready"
    assert view["logs"][0]["mode"] == "sync" and view["logs"][0]["ok"]


async def test_the_create_sync_is_by_the_creator(client, app):
    await client.post("/api/projects", json={"name": "envp"})
    await app.state.environments.wait_idle("envp")
    entries = (await client.get("/api/projects/envp/history")).json()["entries"]
    pins = [e for e in entries if "environment/requirements.txt" in e["paths"]]
    assert pins and all(e["author"] == {"kind": "user", "id": "local"} for e in pins)


async def test_sync_answers_syncing_and_a_second_press_is_409(client, app, project):
    first = await client.post(f"/api/projects/{project}/environment/sync", json={"update": False})
    second = await client.post(f"/api/projects/{project}/environment/sync", json={"update": False})
    assert first.status_code == 200, first.text
    assert first.json()["state"] == "syncing" and first.json()["live"] == "sync"
    assert second.status_code == 409 and second.json()["error"]["code"] == "environment_busy"
    await app.state.environments.wait_idle(project)
    # The create sync and this one.
    assert len(app.state.store.read_environment(project).logs) == 2


async def test_update_is_a_sync_with_the_update_mode(client, app, project):
    body = (await client.post(f"/api/projects/{project}/environment/sync", json={"update": True})).json()
    assert body["live"] == "update"
    await app.state.environments.wait_idle(project)
    view = (await client.get(f"/api/projects/{project}/environment")).json()
    assert view["state"] == "ready" and view["logs"][0]["mode"] == "update"


async def test_an_unknown_project_has_no_environment(client):
    response = await client.get("/api/projects/ghost/environment")
    assert response.status_code == 404
    response = await client.post("/api/projects/ghost/environment/sync", json={})
    assert response.status_code == 404


def test_the_websocket_carries_lines_and_state(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    _roots(tmp_path, monkeypatch)
    app = create_app()
    with TestClient(app) as http:
        assert http.post("/api/projects", json={"name": PROJECT}).status_code == 200
        http.portal.call(app.state.environments.wait_idle, PROJECT)
        with http.websocket_connect(f"/ws?project={PROJECT}") as socket:
            assert http.post(f"/api/projects/{PROJECT}/environment/sync", json={"update": True}).status_code == 200
            frames = []
            while True:
                frame = socket.receive_json()
                frames.append(frame)
                if frame["type"] == "environment.changed" and frame["payload"]["state"] == "ready":
                    break
        http.portal.call(app.state.environments.wait_idle, PROJECT)
    kinds = [frame["type"] for frame in frames]
    assert kinds[0] == "environment.changed" and frames[0]["payload"]["state"] == "syncing"
    lines = [frame["payload"]["line"] for frame in frames if frame["type"] == "environment.line"]
    assert lines and all(isinstance(line, str) for line in lines)
    assert kinds.index("environment.line") < len(kinds) - 1
    assert frames[-1]["payload"]["project"] == PROJECT
    assert frames[-1]["payload"]["logs"][0]["mode"] == "update"


async def test_a_script_run_route_starts_a_script_run(client, app, project):
    await client.post(f"/api/projects/{project}/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
    script = app.state.store.project_root(project) / "agents" / "a" / "workspace" / "s.py"
    script.write_text("import sys\nprint(sys.argv[1:])\n", encoding="utf-8")
    response = await client.post(
        f"/api/projects/{project}/agents/a/script-runs",
        json={"path": "agents/a/workspace/s.py", "args": ["1"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "script" and body["script"]["args"] == ["1"]
    assert body["agent_path"] == "agents/a"
    await _settle(app)
    done = (await client.get(f"/api/projects/{project}/agents/a/runs/{body['run_id']}")).json()
    assert done["status"] == "finished" and done["script"]["exit_code"] == 0


async def test_a_script_run_of_a_file_outside_the_agent_is_refused(client, app, project):
    await client.post(f"/api/projects/{project}/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
    response = await client.post(
        f"/api/projects/{project}/agents/a/script-runs", json={"path": "files/x.py"}
    )
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_name"


async def test_a_script_run_before_the_environment_is_ready_is_409(client, app, project):
    await client.post(f"/api/projects/{project}/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
    script = app.state.store.project_root(project) / "agents" / "a" / "workspace" / "s.py"
    script.write_text("print(1)\n", encoding="utf-8")
    (app.state.store.project_root(project) / "environment" / "requirements.in").write_text(
        "tinyprint\n", encoding="utf-8"
    )
    response = await client.post(
        f"/api/projects/{project}/agents/a/script-runs", json={"path": "agents/a/workspace/s.py"}
    )
    assert response.status_code == 409 and response.json()["error"]["code"] == "environment_not_ready"


async def test_the_worker_down_is_503(tmp_path, monkeypatch, client, project):
    # The pins are current, so the state needs the worker's answer.
    monkeypatch.setenv("WOCAI_WORKER_SOCKET", str(tmp_path / "no-worker.sock"))
    dead = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=dead), base_url="http://test") as http:
        response = await http.get(f"/api/projects/{project}/environment")
    assert response.status_code == 503 and response.json()["error"]["code"] == "worker_unavailable"


async def test_deleting_a_log(client, app, project):
    name = app.state.store.read_environment(project).logs[0].name
    response = await client.delete(f"/api/projects/{project}/environment/logs/{name}")
    assert response.status_code == 200, response.text
    assert response.json()["logs"] == [] and response.json()["state"] == "ready"


async def test_deleting_a_log_that_is_no_log_name_is_refused(client, project):
    response = await client.delete(f"/api/projects/{project}/environment/logs/..%2Fcanvas.json")
    assert response.status_code in (400, 404)
    response = await client.delete(f"/api/projects/{project}/environment/logs/notes.txt")
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_name"


async def test_a_sync_press_with_the_worker_down_answers_syncing_and_logs_the_failure(
    tmp_path, monkeypatch, client, project
):
    """The answer of a started sync is `syncing` whatever the worker says;
    the sync then fails and its log names the reason."""
    monkeypatch.setenv("WOCAI_WORKER_SOCKET", str(tmp_path / "no-worker.sock"))
    dead = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=dead), base_url="http://test") as http:
        response = await http.post(f"/api/projects/{project}/environment/sync", json={})
        assert response.status_code == 200, response.text
        assert response.json()["state"] == "syncing"
        await dead.state.environments.wait_idle(project)
    newest = dead.state.store.read_environment(project).logs[0]
    assert not newest.ok
    text = (dead.state.store.project_root(project) / "environment" / "logs" / newest.name).read_text(encoding="utf-8")
    assert "script worker unavailable" in text


@pytest.mark.parametrize(
    "args",
    [["a"] * 257, ["a" * 4097], ["a" * 4096] * 17],
    ids=["too many", "one too long", "too long in total"],
)
async def test_script_run_arguments_over_the_caps_are_422(client, app, project, args):
    """At most 256 arguments, each at most 4,096 characters, 65,536 in
    total: well under the worker's 1 MiB request."""
    await client.post(f"/api/projects/{project}/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
    script = app.state.store.project_root(project) / "agents" / "a" / "workspace" / "s.py"
    script.write_text("print(1)\n", encoding="utf-8")
    response = await client.post(
        f"/api/projects/{project}/agents/a/script-runs", json={"path": "agents/a/workspace/s.py", "args": args}
    )
    assert response.status_code == 422, response.text
    assert (await client.get(f"/api/projects/{project}/agents/a/runs")).json()["runs"] == []


async def test_script_run_arguments_at_the_caps_are_accepted(client, app, project):
    await client.post(f"/api/projects/{project}/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
    script = app.state.store.project_root(project) / "agents" / "a" / "workspace" / "s.py"
    script.write_text("import sys\nprint(len(sys.argv) - 1)\n", encoding="utf-8")
    response = await client.post(
        f"/api/projects/{project}/agents/a/script-runs",
        json={"path": "agents/a/workspace/s.py", "args": ["a" * 256] * 256},
    )
    assert response.status_code == 200, response.text
    await _settle(app)
    done = (await client.get(f"/api/projects/{project}/agents/a/runs/{response.json()['run_id']}")).json()
    assert done["status"] == "finished"


async def test_a_script_run_has_no_resume(client, app, project):
    """A failed script run is started again as a new script run: the API
    refuses `resume`, and the run view says what the run is."""
    await client.post(f"/api/projects/{project}/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
    script = app.state.store.project_root(project) / "agents" / "a" / "workspace" / "s.py"
    script.write_text("raise SystemExit(3)\n", encoding="utf-8")
    started = await client.post(
        f"/api/projects/{project}/agents/a/script-runs", json={"path": "agents/a/workspace/s.py"}
    )
    run_id = started.json()["run_id"]
    await _settle(app)
    view = (await client.get(f"/api/projects/{project}/agents/a/runs/{run_id}")).json()
    assert view["kind"] == "script" and view["status"] == "failed"
    assert view["stages"] == []
    refused = await client.post(f"/api/projects/{project}/agents/a/runs/{run_id}/resume")
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "name_conflict"
    assert "script run" in refused.json()["error"]["message"]
    assert app.state.runs.busy(project) is None
