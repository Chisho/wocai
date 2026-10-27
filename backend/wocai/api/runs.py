from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator

from wocai.api.deps import current_author, get_runs, get_store
from wocai.api.objects import MutationResponse, run as apply_command
from wocai.runtime.runs import RunManager
from wocai.runtime.stage_run import StageRunPlan
from wocai.runtime.scripts import SCRIPT_ARG_MAX_CHARS, SCRIPT_ARGS_MAX, SCRIPT_ARGS_MAX_TOTAL_CHARS
from wocai.store.commands import Author, DeleteRun
from wocai.store.paths import PathError
from wocai.store.runstate import RunState
from wocai.store.store import ProjectStore

router = APIRouter()


class RunView(RunState):
    """A run as the frontend sees it: the on-disk state plus the one derived
    field the canvas needs, so a run can be matched to its agent node without
    the client rebuilding the path convention."""

    agent_path: str


def run_view(state: RunState) -> RunView:
    """The one place a RunState becomes the shape clients see.

    Public because `main.py` broadcasts the same shape over the WebSocket: a
    `run.changed` payload that differed from what GET returns would make the
    frontend maintain two readers for one thing.
    """
    return RunView(**state.model_dump(), agent_path=f"agents/{state.agent}")


class RunListView(BaseModel):
    runs: list[RunView]


class ScriptRunBody(BaseModel):
    path: str
    """Project-relative: a `.py` file under `agents/<agent>/`."""
    args: Annotated[
        list[Annotated[str, Field(max_length=SCRIPT_ARG_MAX_CHARS)]], Field(max_length=SCRIPT_ARGS_MAX)
    ] = []
    """At most 256 arguments, each at most 4,096 characters, 32,000 in total."""

    @field_validator("args")
    @classmethod
    def _total(cls, args: list[str]) -> list[str]:
        if sum(len(arg) for arg in args) > SCRIPT_ARGS_MAX_TOTAL_CHARS:
            raise ValueError(f"the arguments are longer than {SCRIPT_ARGS_MAX_TOTAL_CHARS:,} characters in total")
        return args


@router.post("/projects/{project_id}/agents/{agent}/runs")
async def start_run(
    project_id: str,
    agent: str,
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> RunView:
    return run_view(await runs.start(project_id, agent, author))


class StageRunBody(BaseModel):
    stage: str = Field(min_length=1, max_length=255)
    """The folder of the stage, for example `20-classify`."""


@router.post("/projects/{project_id}/agents/{agent}/stage-runs")
async def start_stage_run(
    project_id: str,
    agent: str,
    body: StageRunBody,
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> RunView:
    """Answers when the run folder, its header and run.json exist; the copy
    and the stage run on, and the end comes as a `run.changed` event."""
    return run_view(await runs.start_stage(project_id, agent, body.stage, author))


@router.get("/projects/{project_id}/agents/{agent}/stage-runs/plan")
async def stage_run_plan(
    project_id: str,
    agent: str,
    stage: str = Query(..., min_length=1, max_length=255),
    runs: RunManager = Depends(get_runs),
) -> StageRunPlan:
    """What a stage run of `stage` would use. A refusal is in the body, not an
    error (P8); only a missing project is a 404."""
    return runs.plan_stage(project_id, agent, stage)


@router.post("/projects/{project_id}/agents/{agent}/script-runs")
async def start_script_run(
    project_id: str,
    agent: str,
    body: ScriptRunBody,
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> RunView:
    """Answers when the run folder and run.json exist; the script runs on,
    and its end comes as a `run.changed` event."""
    return run_view(await runs.start_script(project_id, agent, body.path, body.args, author))


@router.get("/projects/{project_id}/runs")
async def list_project_runs(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
) -> RunListView:
    live = runs.live_run_ids(project_id)
    return RunListView(runs=[run_view(state) for state in store.list_runs(project_id, live=live)])


@router.get("/projects/{project_id}/agents/{agent}/runs")
async def list_agent_runs(
    project_id: str,
    agent: str,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
) -> RunListView:
    live = runs.live_run_ids(project_id, agent)
    return RunListView(
        runs=[run_view(state) for state in store.list_runs(project_id, agent, live=live)]
    )


@router.get("/projects/{project_id}/agents/{agent}/runs/{run_id}")
async def read_run(
    project_id: str,
    agent: str,
    run_id: str,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
) -> RunView:
    live = runs.live_run_ids(project_id, agent)
    return run_view(store.read_run(project_id, agent, run_id, live=live))


@router.post("/projects/{project_id}/agents/{agent}/runs/{run_id}/resume")
async def resume_run(
    project_id: str,
    agent: str,
    run_id: str,
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> RunView:
    return run_view(await runs.resume(project_id, agent, run_id, author))


@router.post("/projects/{project_id}/agents/{agent}/runs/{run_id}/cancel")
async def cancel_run(
    project_id: str,
    agent: str,
    run_id: str,
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> RunView:
    return run_view(await runs.cancel(project_id, agent, run_id))


@router.delete("/projects/{project_id}/agents/{agent}/runs/{run_id}")
async def delete_run(
    project_id: str,
    agent: str,
    run_id: str,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> MutationResponse:
    if f"{agent}/{run_id}" in runs.live_run_ids(project_id, agent):
        raise PathError(
            "run_in_progress", f"Run {run_id} is still running — cancel it before deleting it."
        )
    cmd = DeleteRun(project=project_id, agent=agent, run_id=run_id)
    return await apply_command(store, cmd, author, project_id)
