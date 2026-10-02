"""The world the phase exit tests run in (Phase 3 and 4).

One app built the production way (`create_app`), the real store, run manager,
loop, both toolsets, the scope gate, the script worker, the hub — and the
file watcher when asked for. The only stand-ins are the two models, both
`tests.fake_llm.ScriptedModel`, chosen by label through `ManyModels`. No test
that uses this world spends a token.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import AsyncIterator

import httpx

from tests.env_helpers import created_env
from tests.user_helpers import set_assistant_model
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.paths import PathError

SECRET = "sk-phase3-must-not-leak"


def with_run_folder(make_reply):
    """A scripted agent reply that needs the run folder the stage context names."""

    def reply(messages):
        found = re.search(r"run folder for this run is (\S+)", messages[1].content or "")
        assert found, "the stage context no longer names the run folder"
        return make_reply(found.group(1).rstrip("."))

    return reply


class ManyModels(ModelManager):
    """A model manager that hands out scripted adapters by label."""

    def __init__(self, config, adapters: dict):
        super().__init__(config=config)
        self._adapters = adapters

    def adapter_for(self, label: str):
        if label not in self._adapters:
            raise PathError("not_found", f"No model labelled {label!r}")
        return self._adapters[label]


async def make_world(
    tmp_path: Path, monkeypatch, project_name: str, *, watch: bool = False
) -> AsyncIterator[tuple[httpx.AsyncClient, object, dict, Path]]:
    """Yield `(http, app, adapters, tmp_path)` for one project with one dropped PDF.

    `watch=True` starts the file watcher the way the app's lifespan does —
    minus the startup scan: `awatch` on the projects root, native events
    inside the container — and stops it on teardown. The ASGI transport never runs the lifespan itself,
    so the harness does the one part of it the exit tests need.
    """
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    for label in ("fake-assistant", "fake-agent"):
        config.save_model(
            ModelEntry(label=label, base_url="http://mock", model="fake-1", api_key=SECRET)
        )
    set_assistant_model(config, "fake-assistant")
    adapters: dict = {}
    app = create_app(model_manager=ManyModels(config, adapters))
    stop = asyncio.Event()
    task = asyncio.create_task(app.state.watcher.run(stop)) if watch else None
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    try:
        async with http:
            await http.post("/api/projects", json={"name": project_name})
            await created_env(app, project_name)
            await http.post(
                f"/api/projects/{project_name}/files",
                data={"x": "0", "y": "200"},
                files={"uploads": ("source.pdf", b"%PDF-1.4 not really", "application/pdf")},
            )
            yield http, app, adapters, tmp_path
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
