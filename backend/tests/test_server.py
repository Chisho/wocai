"""The one recipe of the server (wocai/__main__.py `make_server`): the
address, the event loop and the shutdown limit (BUG-007).

A real server with an open WebSocket of the event hub must stop in a short
time after it is told to stop. Uvicorn waits for the open connections
before it stops the lifespan, and the hub closes its sockets only in the
lifespan: with no limit, the stop never ends.
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
from websockets.sync.client import connect

from wocai.__main__ import SHUTDOWN_LIMIT_S, make_server
from wocai.main import create_app


@pytest.fixture
def keep_policy():
    """`make_server` sets the event loop policy of the process: the test
    puts the earlier one back."""
    previous = asyncio.get_event_loop_policy()
    yield
    asyncio.set_event_loop_policy(previous)


def test_the_server_listens_on_loopback_with_a_shutdown_limit(keep_policy):
    server = make_server("wocai.main:app", 8765)
    assert server.config.host == "127.0.0.1"
    assert server.config.port == 8765
    assert server.config.loop == "asyncio"
    assert server.config.timeout_graceful_shutdown == SHUTDOWN_LIMIT_S == 3
    assert isinstance(asyncio.get_event_loop_policy(), asyncio.WindowsProactorEventLoopPolicy)


def test_a_server_with_an_open_socket_stops_in_time(tmp_path: Path, monkeypatch, keep_policy):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = make_server(create_app(), port)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 20
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline, "the server did not start"
            time.sleep(0.02)
        url = f"http://127.0.0.1:{port}"
        assert httpx.post(f"{url}/api/projects", json={"name": "demo"}).status_code == 200
        with connect(f"ws://127.0.0.1:{port}/ws?project=demo"):
            started = time.monotonic()
            server.should_exit = True
            thread.join(10)
            elapsed = time.monotonic() - started
            assert not thread.is_alive(), "the server did not stop with a socket open"
        assert elapsed < 6
    finally:
        server.should_exit = True
        thread.join(10)
        listener.close()
