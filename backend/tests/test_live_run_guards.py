import asyncio
from pathlib import Path

import httpx
import pytest

from tests.fake_llm import finish
from tests.env_helpers import created_env
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import ConfigStore, ModelEntry


class Blocking:
    """A model that holds the first call open until released, so the run under
    test is genuinely mid-stage rather than racing to finish."""

    label = "blocking"
    max_tokens = None
    send_reasoning = False

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def complete(self, messages, tools):
        self.started.set()
        await self.release.wait()
        return finish([], "done")


class OneModel(ModelManager):
    def __init__(self, config, adapter):
        super().__init__(config=config)
        self._adapter = adapter

    def adapter_for(self, label: str):
        return self._adapter


@pytest.fixture
async def live(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(ModelEntry(label="fake", base_url="http://m", model="f", api_key="fake-api-key-1234567890"))
    blocking = Blocking()
    app = create_app(model_manager=OneModel(config, blocking))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await created_env(app, "demo")
        await http.post(
            "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
        )
        await http.post("/api/projects/demo/agents/extractor/stages", json={"name": "extract"})
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": "fake", "budgets": {"stage_token_budget": None, "max_iterations": None}},
        )
        await http.post("/api/projects/demo/agents/extractor/runs")
        await asyncio.wait_for(blocking.started.wait(), timeout=5)
        yield http, app, blocking
        blocking.release.set()
        await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("DELETE", "/api/projects/demo/agents/extractor", None),
        ("PATCH", "/api/projects/demo/agents/extractor", {"name": "renamed"}),
        ("POST", "/api/projects/demo/agents/extractor/stages", {"name": "late"}),
        ("PATCH", "/api/projects/demo/agents/extractor/stages/10-extract", {"name": "renamed"}),
        ("DELETE", "/api/projects/demo/agents/extractor/stages/10-extract", None),
        ("POST", "/api/projects/demo/agents/extractor/stages/reorder", {"order": ["10-extract"]}),
        ("DELETE", "/api/projects/demo", None),
        ("PATCH", "/api/projects/demo", {"name": "renamed"}),
    ],
)
async def test_structural_edits_are_refused_while_a_run_is_live(live, method, path, body):
    http, _, _ = live
    response = await http.request(method, path, json=body)
    assert response.status_code == 409, f"{method} {path} was allowed mid-run"
    assert response.json()["error"]["code"] == "run_in_progress"


async def test_editing_a_file_is_still_allowed_while_a_run_is_live(live):
    """Only STRUCTURE is frozen. SPEC §6's repair flow has the Assistant fixing
    rules and scripts, and a user may fix a typo in a soul while a run is going;
    neither moves a folder out from under the run."""
    http, _, _ = live
    response = await http.put(
        "/api/projects/demo/file",
        params={"path": "agents/extractor/soul.md"},
        json={"text": "# edited mid-run"},
    )
    assert response.status_code == 200


async def test_another_agent_is_unaffected_by_this_agents_run(live):
    http, _, _ = live
    created = await http.post(
        "/api/projects/demo/agents", json={"name": "other", "position": {"x": 1, "y": 1}}
    )
    assert created.status_code == 200
    assert (await http.delete("/api/projects/demo/agents/other")).status_code == 200


async def test_run_progress_reaches_a_websocket_subscriber(live):
    """The run monitor is fed by these events, so "progress is streamed" has to
    be proved against the real hub rather than assumed from the emit callback."""
    http, app, blocking = live
    queue = app.state.hub.subscribe("demo")
    blocking.release.set()
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    run_events = [event for event in events if event["type"] == "run.changed"]
    assert run_events, "no run.changed event reached the hub"
    assert run_events[-1]["payload"]["status"] == "finished"
    assert run_events[-1]["payload"]["agent_path"] == "agents/extractor"


async def test_deleting_a_live_agents_backing_folder_by_node_id_is_refused(live):
    """Found by review. The node-delete route reaches the same folders the
    guarded structural routes do, just by node id — and with delete_backing it
    rmtree's `agents/<a>/` out from under a running loop."""
    http, _, _ = live
    view = (await http.get("/api/projects/demo")).json()
    agent = next(n for n in view["canvas"]["nodes"] if n["path"] == "agents/extractor")
    response = await http.delete(
        f"/api/projects/demo/nodes/{agent['id']}", params={"delete_backing": "true"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"


async def test_removing_a_node_without_deleting_its_files_is_still_allowed(live):
    """Only the destructive half is frozen: taking a node off the canvas moves
    no folder, and SPEC §12 makes that the non-destructive default."""
    http, _, _ = live
    view = (await http.get("/api/projects/demo")).json()
    agent = next(n for n in view["canvas"]["nodes"] if n["path"] == "agents/extractor")
    response = await http.delete(f"/api/projects/demo/nodes/{agent['id']}")
    assert response.status_code == 200
