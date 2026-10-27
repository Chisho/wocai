"""Helpers for the tests that run the fake Copilot (copilot-local design §12)."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

import wocai
from wocai.api import copilot as copilot_routes
from wocai.copilot.tokens import TokenRegistry
from wocai.store.paths import PathError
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

    When the app has a run manager and an Assistant service, their
    `base_url` becomes this URL, so the `wocai` command of a stage or a turn
    calls this server.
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
        url = f"http://127.0.0.1:{port}"
        for name in ("runs", "assistant"):
            user = getattr(app.state, name, None)
            if user is not None:
                user.base_url = url
        yield url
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
        "label": {"type": ["string", "null"]},
        "minutes": {"type": ["integer", "null"]},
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


class _OnLoop:
    """A toolset whose calls run on `loop`, the event loop of the app that
    owns the toolset. The store's locks belong to that loop: an Assistant
    toolset writes through the store, so a call server on its own thread
    must not run the call there."""

    def __init__(self, toolset, loop: asyncio.AbstractEventLoop) -> None:
        self._toolset = toolset
        self._loop = loop

    def specs(self) -> list[ToolSpec]:
        return self._toolset.specs()

    async def dispatch(self, call: ToolCall) -> ToolResult:
        return await asyncio.wrap_future(
            asyncio.run_coroutine_threadsafe(self._toolset.dispatch(call), self._loop)
        )


class _TokensOnLoop:
    """The tokens of a registry, each grant's toolset run on `loop`."""

    def __init__(self, tokens: TokenRegistry, loop: asyncio.AbstractEventLoop) -> None:
        self._tokens = tokens
        self._loop = loop

    def resolve(self, token: str):
        grant = self._tokens.resolve(token)
        return grant.model_copy(update={"toolset": _OnLoop(grant.toolset, self._loop)})


@contextmanager
def call_server(tokens: TokenRegistry, loop: asyncio.AbstractEventLoop | None = None) -> Iterator[str]:
    """A live server with the two routes of the `wocai` command only, for
    the tokens of `tokens`; gives its base URL.

    For a test whose app runs on the test's own event loop (an ASGI
    transport) or that has no app: the `wocai` command needs a real socket.
    With `loop`, each call runs on that loop (the loop of the app, whose
    store an Assistant toolset writes through); without it, on the thread
    of this server, which is safe only for a toolset that does no write and
    takes no lock, such as a stage toolset."""
    app = FastAPI()
    app.state.tokens = tokens if loop is None else _TokensOnLoop(tokens, loop)
    app.include_router(copilot_routes.router, prefix="/api")

    @app.exception_handler(PathError)
    async def refused(request: Request, exc: PathError) -> JSONResponse:
        status = 401 if exc.code.startswith("token_") else 400
        return JSONResponse(
            status_code=status,
            content={"error": {"code": exc.code, "message": exc.message, "detail": exc.detail}},
        )

    with live_app(app) as url:
        yield url


@contextmanager
def wocai_calls(app: FastAPI) -> Iterator[str]:
    """A `call_server` for the tokens of `app`, with the base URL of the
    app's run manager and Assistant service set to it. Use it in a test
    whose app runs on the test's event loop: each call runs on that loop."""
    with call_server(app.state.tokens, asyncio.get_running_loop()) as url:
        app.state.runs.base_url = url
        app.state.assistant.base_url = url
        yield url


def use_fake_copilot(monkeypatch, tmp_path: Path, runs: list[list[dict]] | None = None) -> Path:
    """Make `create_app` start the fake Copilot, and give it `runs`: one list
    of actions for each start of the fake, in order. Call this before
    `create_app`. Returns the script file; `queue_runs` adds more lists."""
    monkeypatch.setenv("WOCAI_COPILOT_COMMAND", json.dumps(list(fake_command())))
    path = tmp_path / "fake-copilot-runs.json"
    path.write_text(json.dumps({"runs": runs or []}), encoding="utf-8")
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(path))
    return path


def queue_runs(script: Path, runs: list[list[dict]]) -> None:
    """Add `runs` after the lists that the fake has not used yet."""
    queued = json.loads(script.read_text(encoding="utf-8"))["runs"]
    script.write_text(json.dumps({"runs": [*queued, *runs]}), encoding="utf-8")


# The actions of a fake stage. `{run_dir}` is the run folder and
# `{prompt_dir}` the stage's folder in it (see tests/fake_copilot.py).


def say(text: str) -> dict:
    return {"emit": {"type": "assistant.message", "data": {"content": text}}}


def write(path: str, text: str) -> dict:
    return {"write": path, "text": text}


def shell(*argv: str) -> dict:
    return {"shell": list(argv)}


def finish_stage(*outputs: str, report: str = "Done.") -> list[dict]:
    """Write the report to a file, then run `wocai finish-stage` with it, as
    the stage prompt tells Copilot to do."""
    options = [part for output in outputs for part in ("--outputs", output)]
    return [
        write("{prompt_dir}/report.md", report),
        shell("wocai", "finish-stage", *options, "--report", "@{prompt_dir}/report.md"),
    ]


def fail_stage(tried: str, needed: str) -> list[dict]:
    return [shell("wocai", "fail-stage", "--tried", tried, "--needed", needed)]


def final(text: str) -> dict:
    """Copilot's final message: the reply of a turn."""
    return {"emit": {"type": "result", "data": {"content": text}}}
