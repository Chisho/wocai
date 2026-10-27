"""The world the phase exit tests run in (Phase 3 and 4, Pass 8).

One app built the production way (`create_app`), the real store, run
manager, Copilot runner, Assistant service and toolset, the script executor,
the hub — and the file watcher when asked for. The stand-in: Copilot, the
fake Copilot (copilot-local design §12), which plays both the agent stages
and the Assistant turns. A test gives the actions of each next start of the
fake (a stage attempt or a turn) with `copilot_starts`. The `wocai` command
calls a call server on a real socket, and each call runs on the test's event
loop, the loop of the app. No test that uses this world spends a Copilot
request.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import AsyncIterator

import httpx

from tests.copilot_helpers import queue_runs, use_fake_copilot, wocai_calls
from wocai.main import create_app

WOCAI_PRELUDE = """\
import json, subprocess, sys, tempfile


def wocai(*args):
    done = subprocess.run(["wocai", *args], capture_output=True, encoding="utf-8")
    if done.returncode != 0:
        sys.exit(f"wocai {args[0]} failed: {done.stdout}{done.stderr}")
    text = done.stdout.strip()
    return json.loads(text) if text.startswith(("{", "[")) else text


def json_file(value):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as handle:
        json.dump(value, handle)
    return "@" + handle.name

"""
"""What a turn's Python helper starts with: `wocai(...)` runs one `wocai`
command and gives its JSON result, as Copilot reads the output of its shell;
`json_file(value)` gives a JSON value as `@<file>`."""


def copilot_starts(tmp_path: Path, *runs: list[dict]) -> None:
    """Give the fake Copilot of the world in `tmp_path` one list of actions
    for each next start, in order: a stage attempt or an Assistant turn."""
    queue_runs(tmp_path / "fake-copilot-runs.json", list(runs))


def with_wocai(code: str) -> dict:
    """A fake Copilot action: run `code` after WOCAI_PRELUDE in the venv's
    Python, as Copilot runs a command in its shell."""
    return {"shell": ["python", "-c", WOCAI_PRELUDE + code]}


async def make_world(
    tmp_path: Path, monkeypatch, project_name: str, *, watch: bool = False
) -> AsyncIterator[tuple[httpx.AsyncClient, object, Path]]:
    """Yield `(http, app, tmp_path)` for one project with one dropped PDF.

    `watch=True` starts the file watcher the way the app's lifespan does —
    minus the startup scan — and stops it on teardown. The ASGI transport
    never runs the lifespan itself, so the harness does the one part of it
    the exit tests need. An Assistant turn reconciles the project at its
    end in either case.
    """
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    use_fake_copilot(monkeypatch, tmp_path)
    app = create_app()
    stop = asyncio.Event()
    task = asyncio.create_task(app.state.watcher.run(stop)) if watch else None
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    try:
        with wocai_calls(app):
            async with http:
                await http.post("/api/projects", json={"name": project_name})
                await http.post(
                    f"/api/projects/{project_name}/files",
                    data={"x": "0", "y": "200"},
                    files={"uploads": ("source.pdf", b"%PDF-1.4 not really", "application/pdf")},
                )
                yield http, app, tmp_path
    finally:
        if task is not None:
            stop.set()
            await asyncio.wait([task], timeout=5)
            assert task.done(), "the watcher did not stop"
            if not task.cancelled() and task.exception() is not None:
                raise task.exception()


async def settle(app) -> None:
    """Wait for every Assistant turn and every run the app has in flight."""
    await asyncio.gather(*list(app.state.assistant._tasks.values()), return_exceptions=True)
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


def drain(queue: asyncio.Queue) -> list[dict]:
    frames = []
    while not queue.empty():
        frames.append(queue.get_nowait())
    return frames
