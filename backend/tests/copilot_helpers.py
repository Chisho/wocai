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
from fastapi import FastAPI

import wocai
from wocai.copilot.exchange import Exchange, Grant, in_pool
from wocai.store.attempts import AttemptFolder, AttemptStore
from wocai.store.author import Author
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

    For a test of the whole app with its lifespan (the file watcher, the
    sweeps, the stop of runs and turns): start and stop happen inside this
    context. The thread runs a Proactor event loop (`loop="asyncio"`), which
    the app requires. On exit the server stops and the thread ends; if the
    server does not stop in 10 seconds the context raises. The `wocai`
    command of a stage or a turn needs no server: it uses the exchange.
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
        arguments = call.arguments
        if call.name == "echo":
            return ToolResult(content=arguments["text"])
        if call.name == "say_twice":
            return ToolResult(content=arguments["text"] * 2)
        if call.name == "shape":
            return ToolResult(content=json.dumps(arguments, sort_keys=True))
        return ToolResult(content="No.", is_error=True)


def attempt_folders(attempts: AttemptStore) -> list[str]:
    """The names in the attempts folder: each one an attempt that lives, or
    the leftover of one that did not end cleanly."""
    return sorted(path.name for path in attempts.root.iterdir()) if attempts.root.exists() else []


def turn_grant(toolset, project: str = "demo") -> Grant:
    """A grant of a turn for `toolset`."""
    return Grant(project=project, author=Author(kind="assistant", id="t1"), toolset=toolset)


class ThreadExchange:
    """An attempt folder and its exchange on an event loop of a thread of
    its own (`exchange_thread`)."""

    def __init__(self, attempts: AttemptStore, grant: Grant) -> None:
        self._attempts = attempts
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        self.folder, self.exchange = self._on_loop(self._start(grant))
        self._ended = False

    def _on_loop(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self._loop).result(30)

    async def _start(self, grant: Grant) -> tuple[AttemptFolder, Exchange]:
        folder = await in_pool(self._attempts.make)
        exchange = Exchange(self._attempts, folder, grant)
        await exchange.start()
        return folder, exchange

    async def _end(self) -> None:
        await self.exchange.stop()
        await in_pool(self._attempts.remove, self.folder)

    def end(self) -> None:
        """End the attempt: the exchange stops and the folder goes."""
        if not self._ended:
            self._ended = True
            self._on_loop(self._end())

    def close(self) -> None:
        try:
            self.end()
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(10)
            self._loop.close()


@contextmanager
def exchange_thread(attempts: AttemptStore, grant: Grant) -> Iterator[ThreadExchange]:
    """An attempt folder and its exchange for `grant`, on an event loop of a
    thread of its own. For a test that runs `wocai` with `subprocess.run`,
    which blocks the test's own loop. Only for a toolset that takes no lock
    of another loop (`EchoToolset`). At the end the exchange stops and the
    folder goes, as at the end of an attempt."""
    live = ThreadExchange(attempts, grant)
    try:
        yield live
    finally:
        live.close()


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
