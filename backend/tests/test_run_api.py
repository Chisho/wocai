"""The run routes, with the fake Copilot as each stage attempt."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from tests.copilot_helpers import fake_command, finish_stage, say, wocai_calls, write, write_script
from wocai.main import create_app
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.runstate import RunState

EACH_STAGE = [write("{run_dir}/{stage}.md", "done\n"), *finish_stage("{run_dir}/{stage}.md", report="Stage done.")]
"""Every stage attempt in this file: one file named after the stage."""


def use_copilot(monkeypatch, tmp_path: Path, actions: list[dict]) -> None:
    """The fake Copilot for `create_app`, doing `actions` at each start."""
    monkeypatch.setenv("WOCAI_COPILOT_COMMAND", json.dumps(list(fake_command())))
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(write_script(tmp_path, actions)))


@pytest.fixture
async def running_app(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    # A configured key: the redactor of the plan route knows it.
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="fake-api-key-1234567890"))
    use_copilot(monkeypatch, tmp_path, EACH_STAGE)
    app = create_app()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    with wocai_calls(app):
        async with http:
            await http.post("/api/projects", json={"name": "demo"})
            await http.post(
                "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
            )
            for name in ("extract", "report"):
                await http.post("/api/projects/demo/agents/extractor/stages", json={"name": name})
            await http.patch(
                "/api/projects/demo/agents/extractor/settings", json={"model": "gpt-test"}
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
    assert body["model"] == "gpt-test"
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


async def test_an_agent_with_no_model_runs_on_the_default_of_copilot(running_app):
    """No model is not a refusal (copilot-local design §8.2)."""
    http, app = running_app
    await http.patch("/api/projects/demo/agents/extractor/settings", json={"model": None})
    response = await http.post("/api/projects/demo/agents/extractor/runs")
    assert response.status_code == 200, response.text
    assert response.json()["model"] is None
    await settle(app)
    done = (await http.get(f"/api/projects/demo/agents/extractor/runs/{response.json()['run_id']}")).json()
    assert done["status"] == "finished", done["reason"]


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
    monkeypatch.setenv("WOCAI_STATIC_ROOT", "")
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    use_copilot(monkeypatch, tmp_path, [say("working"), {"sleep": 60}])
    app = create_app()

    async def started(run_id: str) -> None:
        log = tmp_path / "projects/demo/agents/extractor/runs" / run_id / "run.log"
        for _ in range(600):
            if log.exists() and "[message] 10-extract working" in log.read_text(encoding="utf-8"):
                return
            await asyncio.sleep(0.05)
        raise AssertionError("the fake Copilot did not start")

    async with app.router.lifespan_context(app):
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        async with http:
            await http.post("/api/projects", json={"name": "demo"})
            await http.post(
                "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
            )
            await http.post("/api/projects/demo/agents/extractor/stages", json={"name": "extract"})
            run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
            await started(run_id)

    store = app.state.store
    assert app.state.runs.live_run_ids("demo") == set()
    folder = f"agents/extractor/runs/{run_id}"
    assert "[stop] backend stopped during 10-extract; run interrupted" in (
        store.read_file("demo", f"{folder}/run.log").text
    )
    on_disk = RunState.model_validate_json(store.read_file("demo", f"{folder}/run.json").text)
    assert on_disk.status == "running"
    assert store.read_run("demo", "extractor", run_id, live=set()).status == "interrupted"


# -- Pass 8: the stage-run routes --------------------------------------


async def test_the_stage_run_route_returns_a_stage_run_view(running_app):
    http, app = running_app
    full = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    response = await http.post(
        "/api/projects/demo/agents/extractor/stage-runs", json={"stage": "20-report"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "stage"
    assert body["agent_path"] == "agents/extractor"
    assert body["stage_run"]["stage"] == "20-report"
    assert (body["stage_run"]["position"], body["stage_run"]["total"]) == (2, 2)
    assert body["stage_run"]["source"] == full
    assert [stage["folder"] for stage in body["stages"]] == ["20-report"]
    await settle(app)
    done = (await http.get(f"/api/projects/demo/agents/extractor/runs/{body['run_id']}")).json()
    assert done["status"] == "finished" and done["kind"] == "stage"


async def test_a_refused_stage_run_start_is_an_error_with_its_code(running_app):
    http, _ = running_app
    no_source = await http.post(
        "/api/projects/demo/agents/extractor/stage-runs", json={"stage": "20-report"}
    )
    assert no_source.status_code == 409
    assert no_source.json()["error"]["code"] == "upstream_not_produced"
    no_stage = await http.post(
        "/api/projects/demo/agents/extractor/stage-runs", json={"stage": "25-x"}
    )
    assert no_stage.status_code == 404
    assert no_stage.json()["error"]["message"] == "Agent 'extractor' has no stage '25-x'"
    assert (await http.get("/api/projects/demo/agents/extractor/runs")).json()["runs"] == []


async def test_the_plan_route_gives_the_source_and_a_refusal_in_the_body(running_app):
    http, app = running_app
    url = "/api/projects/demo/agents/extractor/stage-runs/plan"
    refused = await http.get(url, params={"stage": "20-report"})
    assert refused.status_code == 200, refused.text
    plan = refused.json()
    assert plan["refusal"]["code"] == "upstream_not_produced"
    assert "10-extract" in plan["refusal"]["message"]
    assert plan["source"] is None
    assert (plan["position"], plan["total"]) == (2, 2)

    full = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    plan = (await http.get(url, params={"stage": "20-report"})).json()
    assert plan["refusal"] is None
    assert plan["source"] == full
    assert [stage["folder"] for stage in plan["stages"]] == ["10-extract"]
    assert plan["stages"][0]["made_in"] == full
    assert (await http.get("/api/projects/demo/agents/extractor/runs")).json()["runs"][0]["run_id"] == full

    first = (await http.get(url, params={"stage": "10-extract"})).json()
    assert first["refusal"] is None and first["source"] is None and first["stages"] == []

    missing = await http.get(
        "/api/projects/nowhere/agents/extractor/stage-runs/plan", params={"stage": "20-report"}
    )
    assert missing.status_code == 404

    ghost = await http.get(
        "/api/projects/demo/agents/ghost/stage-runs/plan", params={"stage": "20-report"}
    )
    assert ghost.status_code == 200, ghost.text
    assert ghost.json()["refusal"]["code"] == "not_found"
    no_stage = await http.get(url, params={"stage": "25-x"})
    assert no_stage.status_code == 200, no_stage.text
    assert no_stage.json()["refusal"] == {
        "code": "not_found",
        "message": "Agent 'extractor' has no stage '25-x'",
    }


async def test_the_plan_route_redacts_a_key_in_its_text(running_app):
    http, _ = running_app
    key = "fake-api-key-1234567890"
    response = await http.get(
        "/api/projects/demo/agents/extractor/stage-runs/plan", params={"stage": key}
    )
    assert response.status_code == 200, response.text
    assert key not in response.text
    assert response.json()["refusal"]["code"] == "not_found"


def test_the_stage_run_codes_are_mapped():
    from wocai.main import _STATUS_FOR_CODE

    assert _STATUS_FOR_CODE["copy_too_large"] == 413
    assert _STATUS_FOR_CODE["copy_source"] == 400


async def test_a_stage_name_over_255_characters_is_422(running_app):
    http, _ = running_app
    long = "x" * 256
    posted = await http.post("/api/projects/demo/agents/extractor/stage-runs", json={"stage": long})
    assert posted.status_code == 422
    planned = await http.get(
        "/api/projects/demo/agents/extractor/stage-runs/plan", params={"stage": long}
    )
    assert planned.status_code == 422
    empty = await http.post("/api/projects/demo/agents/extractor/stage-runs", json={"stage": ""})
    assert empty.status_code == 422
    no_query = await http.get("/api/projects/demo/agents/extractor/stage-runs/plan")
    assert no_query.status_code == 422
