"""BUG-007: a socket blocked on its queue forever wedged uvicorn's reloader
(and would make `docker stop` wait the whole grace period). The hub now
closes every subscriber at shutdown and the socket ends with 1001."""

from __future__ import annotations

import asyncio

import pytest
from starlette.testclient import TestClient

from wocai.hub import EventHub
from wocai.main import create_app


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_STATIC_ROOT", raising=False)
    (tmp_path / "projects").mkdir()
    return create_app()


def test_close_wakes_every_subscriber_and_refuses_new_ones():
    hub = EventHub()
    queue = hub.subscribe("demo")
    hub.close()
    assert queue.get_nowait() is None
    late = hub.subscribe("demo")
    assert late.get_nowait() is None
    assert hub.closed


def test_a_socket_ends_with_going_away_when_the_hub_closes(app):
    with TestClient(app) as client:
        client.post("/api/projects", json={"name": "demo"})
        # The create sync sends its own events: wait for its end first.
        client.portal.call(app.state.environments.wait_idle, "demo")
        with client.websocket_connect("/ws?project=demo") as socket:
            client.portal.call(app.state.hub.close)
            message = socket.receive()
            assert message["type"] == "websocket.close"
            assert message["code"] == 1001


async def test_broadcast_after_close_is_a_no_op():
    hub = EventHub()
    queue = hub.subscribe("demo")
    hub.close()
    await hub.broadcast("demo", "canvas.changed", {}, {"kind": "user", "id": "local"})
    assert queue.get_nowait() is None
    assert queue.empty()
