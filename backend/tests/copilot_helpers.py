"""Helpers for the tests that run the fake Copilot (copilot-local design §12)."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI

import wocai
from wocai.tooltypes import ToolCall, ToolResult, ToolSpec

REPO = Path(wocai.__file__).parents[2]
VENV_SCRIPTS = REPO / ".venv" / "Scripts"
WOCAI_EXE = VENV_SCRIPTS / "wocai.exe"


def fake_command() -> tuple[str, ...]:
    """The command that starts the fake Copilot: the venv's Python and the
    fake's script."""
    return (str(VENV_SCRIPTS / "python.exe"), str(Path(__file__).with_name("fake_copilot.py")))


def write_script(tmp_path: Path, actions: list[dict]) -> Path:
    """Write the actions the fake does. Give the path to the fake in the
    FAKE_COPILOT_SCRIPT variable."""
    path = tmp_path / "fake-copilot-script.json"
    path.write_text(json.dumps(actions), encoding="utf-8")
    return path


@contextmanager
def live_app(app: FastAPI) -> Iterator[str]:
    """Run `app` under uvicorn in a background thread on a free port of
    127.0.0.1, and give its base URL (`http://127.0.0.1:<port>`).

    A subprocess, such as `wocai.exe` run by the fake Copilot, cannot reach
    Starlette's TestClient, so it needs a real socket. The thread runs a
    Proactor event loop (`loop="asyncio"`), which the app requires. The app
    runs its lifespan: start and stop happen inside this context. On exit the
    server stops and the thread ends; if the server does not stop in 10
    seconds the context raises. Give the URL to the subprocess in `WOCAI_URL`.
    """
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, loop="asyncio", log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 20
        while not server.started:
            if not thread.is_alive():
                raise RuntimeError("The test server stopped before it started.")
            if time.monotonic() > deadline:
                raise RuntimeError("The test server did not start in 20 seconds.")
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)
        listener.close()
        if thread.is_alive():
            raise RuntimeError("The test server did not stop in 10 seconds.")


SHAPE_PARAMETERS = {
    "type": "object",
    "properties": {
        "count": {"type": "integer", "description": "A whole number."},
        "ratio": {"type": "number"},
        "flag": {"type": "boolean"},
        "names": {"type": "array", "items": {"type": "string"}},
        "data": {"type": "object", "description": "Any object."},
        "note_text": {"type": "string"},
    },
}


class EchoToolset:
    """A small toolset for the tests of the `wocai` command. `echo` gives its
    text back. `say_twice` gives it two times (a name with an underscore). `refuse` says "No." as an error. `shape` gives its arguments
    back as JSON, so a test sees how the command typed each one. Each call is
    in `calls`, so a test can see that a refused call ran nothing."""

    def __init__(self) -> None:
        self.calls: list[ToolCall] = []

    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="echo",
                description="Give the text back.",
                parameters={
                    "type": "object",
                    "properties": {"text": {"type": "string", "description": "The text."}},
                    "required": ["text"],
                },
            ),
            ToolSpec(name="refuse", description="Always say no.", parameters={"type": "object"}),
            ToolSpec(
                name="say_twice",
                description="Give the text two times.",
                parameters={
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
            ),
            ToolSpec(
                name="shape",
                description="Give the arguments back as JSON.",
                parameters=SHAPE_PARAMETERS,
            ),
        ]

    async def dispatch(self, call: ToolCall) -> ToolResult:
        self.calls.append(call)
        arguments = json.loads(call.arguments)
        if call.name == "echo":
            return ToolResult(content=arguments["text"])
        if call.name == "say_twice":
            return ToolResult(content=arguments["text"] * 2)
        if call.name == "shape":
            return ToolResult(content=json.dumps(arguments, sort_keys=True))
        return ToolResult(content="No.", is_error=True)
