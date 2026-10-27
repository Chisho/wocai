"""Security I-1: the Host and Origin checks.

Every case runs against the DEFAULT host list — `conftest.py`'s
`WOCAI_ALLOWED_HOSTS` is removed here — with the client presenting
`Host: localhost`, the name a real browser on this machine presents.
"""

from __future__ import annotations

import httpx
import pytest
from starlette.testclient import TestClient, WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from wocai.api.guard import origin_allowed
from wocai.main import create_app

EVIL = {"Origin": "https://evil.example", "Host": "evil.example"}
EVIL_ORIGIN = {"Origin": "https://evil.example"}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_STATIC_ROOT", "")
    monkeypatch.delenv("WOCAI_ALLOWED_HOSTS", raising=False)
    (tmp_path / "projects").mkdir()
    return create_app()


@pytest.fixture
def http(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")


async def test_a_foreign_host_is_refused_before_any_route_runs(http, tmp_path):
    """DNS rebinding: the page's name resolves to 127.0.0.1, so the request
    arrives with a Host the app does not answer to."""
    async with http:
        response = await http.post("/api/projects", json={"name": "csrf"}, headers=EVIL)
        assert response.status_code == 400
        assert (await http.get("/api/health", headers={"Host": "evil.example"})).status_code == 400
    assert not (tmp_path / "projects" / "csrf").exists()


async def test_a_foreign_origin_may_read_but_not_change_state(http, tmp_path):
    """Cross-site simple requests: a form POST from another page is never
    preflighted, so the server itself must refuse it."""
    async with http:
        response = await http.post("/api/projects", json={"name": "csrf"}, headers=EVIL_ORIGIN)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden_origin"
        assert "evil.example" in response.json()["error"]["message"]
        assert (await http.get("/api/health", headers=EVIL_ORIGIN)).status_code == 200
        run = await http.post("/api/projects/csrf/agents/nope/runs", headers=EVIL_ORIGIN)
        assert run.status_code == 403
    assert not (tmp_path / "projects" / "csrf").exists()


async def test_another_site_cannot_start_the_copilot_check(http):
    """The check starts a process, so it is a POST (ruling R34, F16): the
    Origin guard refuses it from another site, and a GET starts nothing."""
    async with http:
        refused = await http.post("/api/copilot/check", headers=EVIL_ORIGIN)
        assert refused.status_code == 403
        assert refused.json()["error"]["code"] == "forbidden_origin"
        assert (await http.get("/api/copilot/check")).status_code == 405


async def test_a_null_origin_is_refused(http):
    async with http:
        response = await http.post("/api/projects", json={"name": "x"}, headers={"Origin": "null"})
    assert response.status_code == 403


async def test_loopback_origins_and_no_origin_pass(http, tmp_path):
    """The Vite dev server, the e2e UI and a plain curl all reach the API."""
    async with http:
        for name, origin in (
            ("vite", "http://localhost:5173"),
            ("e2e", "http://127.0.0.1:5174"),
            ("six", "http://[::1]:8700"),
        ):
            response = await http.post("/api/projects", json={"name": name}, headers={"Origin": origin})
            assert response.status_code == 200, (origin, response.text)
        response = await http.post("/api/projects", json={"name": "curl"})
        assert response.status_code == 200
    for name in ("vite", "e2e", "six", "curl"):
        assert (tmp_path / "projects" / name).is_dir()


async def test_a_host_named_in_the_environment_is_allowed_as_an_origin_too(tmp_path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_STATIC_ROOT", "")
    monkeypatch.setenv("WOCAI_ALLOWED_HOSTS", "wocai.lan")
    (tmp_path / "projects").mkdir()
    app = create_app()
    assert app.state.settings.allowed_hosts == ("localhost", "127.0.0.1", "[::1]", "wocai.lan")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://wocai.lan") as http:
        response = await http.post(
            "/api/projects", json={"name": "lan"}, headers={"Origin": "http://wocai.lan:8700"}
        )
        assert response.status_code == 200, response.text
        assert (await http.get("/api/health", headers={"Host": "localhost"})).status_code == 200


def test_the_socket_refuses_a_foreign_origin_and_accepts_a_loopback_one(app):
    """TestClient's `websocket_connect` always presents `Host: testserver`,
    whatever the base URL, so each connect names its Host itself."""
    good_host = {"Host": "localhost"}
    with TestClient(app, base_url="http://localhost") as client:
        client.post("/api/projects", json={"name": "demo"})
        # The create sync sends its own events: wait for its end first.
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect("/ws?project=demo", headers=good_host | EVIL_ORIGIN):
                pass
        assert refused.value.code == 1008
        with client.websocket_connect(
            "/ws?project=demo", headers=good_host | {"Origin": "http://localhost:5173"}
        ) as socket:
            client.portal.call(app.state.hub.close)
            assert socket.receive()["code"] == 1001
        with client.websocket_connect("/ws?project=demo", headers=good_host) as socket:
            assert socket.receive()["code"] == 1001
        with pytest.raises(WebSocketDenialResponse) as denied:
            with client.websocket_connect("/ws?project=demo", headers=EVIL):
                pass
        assert denied.value.status_code == 400


@pytest.mark.parametrize(
    "origin, allowed",
    [
        (None, True),
        ("http://localhost:5173", True),
        ("http://127.0.0.1", True),
        ("http://[::1]:8700", True),
        ("http://LOCALHOST", True),
        ("https://evil.example", False),
        ("http://localhost.evil.example", False),
        ("null", False),
        ("", False),
    ],
)
def test_origin_allowed_by_host_only(origin, allowed):
    assert origin_allowed(origin, ("localhost", "127.0.0.1", "[::1]")) is allowed
