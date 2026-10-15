import asyncio
from pathlib import Path

import httpx
import pytest

from tests.fake_llm import ScriptedModel, finish
from tests.env_helpers import created_env
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.runstate import RunState


class OneModel(ModelManager):
    def __init__(self, config: ConfigStore, adapter) -> None:
        super().__init__(config=config)
        self._adapter = adapter

    def adapter_for(self, label: str):
        return self._adapter


@pytest.fixture
async def running_app(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="fake-api-key-1234567890"))
    model = ScriptedModel([finish([], "Stage done."), finish([], "Second stage done.")])
    app = create_app(model_manager=OneModel(config, model))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await created_env(app, "demo")
        await http.post(
            "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
        )
        for name in ("extract", "report"):
            await http.post("/api/projects/demo/agents/extractor/stages", json={"name": name})
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": "fake", "budgets": {"stage_token_budget": None, "max_iterations": None}},
        )
        yield http, app


async def settle(app) -> None:
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


async def test_starting_a_run_returns_immediately_with_a_run_view(running_app):
    """A run takes minutes. The POST must not hold the request open for them —
    it returns the run, and progress arrives over the WebSocket."""
    http, app = running_app
    response = await http.post("/api/projects/demo/agents/extractor/runs")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] in ("running", "pending")
    assert body["agent_path"] == "agents/extractor"
    assert body["model"]["name"] == "fake-1"
    assert len(body["stages"]) == 2
    await settle(app)


async def test_a_finished_run_is_readable_afterwards(running_app):
    http, app = running_app
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    body = (await http.get(f"/api/projects/demo/agents/extractor/runs/{run_id}")).json()
    assert body["status"] == "finished"
    assert [stage["status"] for stage in body["stages"]] == ["finished", "finished"]


async def test_runs_are_listed_per_agent_and_per_project(running_app):
    http, app = running_app
    await http.post("/api/projects/demo/agents/extractor/runs")
    await settle(app)
    per_agent = (await http.get("/api/projects/demo/agents/extractor/runs")).json()["runs"]
    per_project = (await http.get("/api/projects/demo/runs")).json()["runs"]
    assert len(per_agent) == 1
    assert [run["run_id"] for run in per_project] == [run["run_id"] for run in per_agent]


async def test_an_agent_with_no_model_is_refused_with_a_pointer_to_settings(running_app):
    http, _ = running_app
    await http.patch(
        "/api/projects/demo/agents/extractor/settings",
        json={"model": None, "budgets": {"stage_token_budget": None, "max_iterations": None}},
    )
    response = await http.post("/api/projects/demo/agents/extractor/runs")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "model_not_configured"
    assert "settings" in error["message"].lower()


async def test_deleting_a_finished_run_removes_it(running_app):
    http, app = running_app
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    deleted = await http.delete(f"/api/projects/demo/agents/extractor/runs/{run_id}")
    assert deleted.status_code == 200, deleted.text
    assert (await http.get("/api/projects/demo/agents/extractor/runs")).json()["runs"] == []


async def test_resuming_a_finished_run_is_refused(running_app):
    http, app = running_app
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    response = await http.post(f"/api/projects/demo/agents/extractor/runs/{run_id}/resume")
    assert response.status_code == 409


async def test_cancelling_a_run_that_is_not_running_is_a_404(running_app):
    http, app = running_app
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    response = await http.post(f"/api/projects/demo/agents/extractor/runs/{run_id}/cancel")
    assert response.status_code == 404


async def test_no_run_response_ever_carries_a_key_or_a_base_url(running_app):
    """A run record names the model that ran it (CR-002 delta A) and nothing
    else about the provider — a project folder is portable and carries no
    secrets."""
    http, app = running_app
    await http.post("/api/projects/demo/agents/extractor/runs")
    await settle(app)
    body = (await http.get("/api/projects/demo/runs")).text
    assert "api_key" not in body
    assert "base_url" not in body
    assert "http://mock" not in body


async def test_the_app_stopping_cancels_a_live_run_which_then_reads_back_interrupted(
    tmp_path: Path, monkeypatch
):
    """BUG-027, through the real lifespan: its exit asks the RunManager to
    stop, the run logs that the backend stopped it, and run.json is left for
    the read to derive `interrupted` from (SPEC §5)."""
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_STATIC_ROOT", raising=False)
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="fake-api-key-1234567890"))
    started = asyncio.Event()

    class Hanging:
        label = "fake"
        max_tokens = None
        send_reasoning = False

        async def complete(self, messages, tools):
            started.set()
            await asyncio.sleep(3600)

    app = create_app(model_manager=OneModel(config, Hanging()))
    async with app.router.lifespan_context(app):
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        async with http:
            await http.post("/api/projects", json={"name": "demo"})
            await created_env(app, "demo")
            await http.post(
                "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
            )
            await http.post("/api/projects/demo/agents/extractor/stages", json={"name": "extract"})
            await http.patch("/api/projects/demo/agents/extractor/settings", json={"model": "fake"})
            run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
            await asyncio.wait_for(started.wait(), timeout=5)

    store = app.state.store
    assert app.state.runs.live_run_ids("demo") == set()
    folder = f"agents/extractor/runs/{run_id}"
    assert "[stop] backend stopped during 10-extract; run interrupted" in (
        store.read_file("demo", f"{folder}/run.log").text
    )
    on_disk = RunState.model_validate_json(store.read_file("demo", f"{folder}/run.json").text)
    assert on_disk.status == "running"
    assert store.read_run("demo", "extractor", run_id, live=set()).status == "interrupted"
