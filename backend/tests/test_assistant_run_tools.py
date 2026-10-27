"""The run tools of the Assistant's toolset (SPEC §6): start_run,
resume_run, wait_for_run and get_run_status, with real runs whose stages the
fake Copilot does."""

import asyncio
import json
from pathlib import Path

import pytest

from tests.copilot_helpers import call_server, fail_stage, finish_stage, queue_runs, write
from tests.local_runs import run_manager, toolset_changes
from wocai.assistant.tools import AssistantToolset
from wocai.copilot.tokens import TokenRegistry
from wocai.runtime.runs import RunManager
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    UpdateAgentSettings,
)
from wocai.store.config import ConfigStore
from wocai.store.store import ProjectStore
from wocai.tooltypes import ToolCall

USER = Author()
TURN = Author(kind="assistant", id="20260916-120000")


REPORTED = [write("{run_dir}/report.md", "# r\n"), *finish_stage("{run_dir}/report.md", report="Wrote the report.")]
"""The one stage of the agent, as the fake Copilot does it."""


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake-agent"), USER
    )
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "report.md"}]), USER
    )

    script = tmp_path / "fake-copilot-runs.json"
    script.write_text('{"runs": []}', encoding="utf-8")
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(script))
    tokens = TokenRegistry()

    def make(*stages: list[dict]) -> tuple[RunManager, AssistantToolset]:
        """A run manager and the toolset; each stage attempt of a run is the
        next list of `stages`, done by the fake Copilot."""
        queue_runs(script, list(stages))
        runs = run_manager(store=store, config=config, tokens=tokens, base_url=url)
        return runs, AssistantToolset(store=store, runs=runs, project="demo", author=TURN)

    with call_server(tokens) as url:
        yield store, make


async def call(toolset, tool, **arguments):
    return await toolset.dispatch(ToolCall(id="c1", name=tool, arguments=json.dumps(arguments)))


def payload(result) -> dict:
    assert not result.is_error, result.content
    return json.loads(result.content)


async def test_start_wait_and_status_round_trip(world):
    store, make = world
    runs, toolset = make(REPORTED)
    started = payload(await call(toolset, "start_run", agent="extractor"))
    assert started["status"] == "running"
    assert toolset_changes(toolset)[-1].command == "start_run"
    done = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=30))
    assert done["status"] == "finished"
    assert done["stages"] == [
        {"folder": "10-extract", "status": "finished", "reason": None,
         "outputs": [f"agents/extractor/runs/{started['run_id']}/report.md"]}
    ]
    assert done["report"] == f"agents/extractor/runs/{started['run_id']}/run-report.md"
    latest = payload(await call(toolset, "get_run_status", agent="extractor"))
    assert latest["run_id"] == started["run_id"] and latest["status"] == "finished"


async def test_a_failed_run_is_resumed_from_its_failed_stage(world):
    store, make = world
    runs, toolset = make(fail_stage("read the input", "the input is empty"), REPORTED)
    started = payload(await call(toolset, "start_run", agent="extractor"))
    failed = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=30))
    assert failed["status"] == "failed" and "the input is empty" in failed["stages"][0]["reason"]
    resumed = payload(await call(toolset, "resume_run", agent="extractor", run_id=started["run_id"]))
    assert resumed["run_id"] == started["run_id"]
    done = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=30))
    assert done["status"] == "finished"
    assert store.read_run("demo", "extractor", started["run_id"], live=set()).stages[0].attempts == 2


async def test_start_run_refusals_are_tool_errors(world):
    store, make = world
    _, toolset = make()
    missing = await call(toolset, "start_run", agent="ghost")
    assert missing.is_error and "ghost" in missing.content
    no_run = await call(toolset, "get_run_status", agent="extractor")
    assert no_run.is_error and "no runs" in no_run.content.lower()


async def test_wait_timeout_is_capped_and_returns_a_running_run(world):
    store, make = world
    runs, toolset = make([{"wait_for": "release"}, *REPORTED])
    started = payload(await call(toolset, "start_run", agent="extractor"))
    still = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=0))
    assert still["status"] == "running"
    (store.project_root("demo") / "agents/extractor/workspace/release").write_text("go")
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)
