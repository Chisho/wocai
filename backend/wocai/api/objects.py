from __future__ import annotations

from functools import partial

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from wocai.api.deps import current_author, get_runs, get_store
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    Command,
    CommandResult,
    CreateAgent,
    CreateScript,
    CreateStage,
    DeleteAgent,
    DeleteStage,
    PlaceStage,
    RenameAgent,
    RenameStage,
    ReorderStages,
)
from wocai.runtime.runs import RunManager
from wocai.store.store import ProjectStore, ProjectView

router = APIRouter()


class MutationResponse(BaseModel):
    project: ProjectView
    node_id: str | None = None
    edge_id: str | None = None
    renamed: dict[str, str] = Field(default_factory=dict)
    """An import's written path → the path it asked for, for each file whose
    name was taken (R9). The Files panel's toast names them."""


def assert_no_live_run(runs: RunManager, project_id: str, agent: str | None = None) -> None:
    """The structural-edit guard, kept at this name for the routes. The check
    itself lives on the run manager so the Assistant's tools share it
    without importing the API layer."""
    runs.assert_no_live_run(project_id, agent)


def assert_free_agent(
    store: ProjectStore, runs: RunManager, project_id: str, agent: str
) -> None:
    """The structural-edit guard for an agent name from a request. The exact
    name first: the guard compares names as text, but NTFS also opens the
    folder for another case or for its 8.3 name."""
    store.require_agent(project_id, agent)
    runs.assert_no_live_run(project_id, agent)


def respond(store: ProjectStore, result: CommandResult, project_id: str) -> MutationResponse:
    return MutationResponse(
        project=store.get_project(project_id),
        node_id=result.node_id,
        edge_id=result.edge_id,
        renamed=result.renamed,
    )


async def run(store: ProjectStore, cmd: Command, author: Author, project_id: str) -> MutationResponse:
    return respond(store, await store.apply(cmd, author), project_id)


class NewAgent(BaseModel):
    name: str
    position: Position


class Rename(BaseModel):
    name: str


class NewStage(BaseModel):
    name: str
    after: int | None = None
    at_front: bool = False


class StageOrder(BaseModel):
    order: list[str]


class NewScript(BaseModel):
    owner: str
    name: str
    position: Position


@router.post("/projects/{project_id}/agents")
async def create_agent(
    project_id: str,
    body: NewAgent,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = CreateAgent(project=project_id, name=body.name, position=body.position)
    return await run(store, cmd, author, project_id)


@router.patch("/projects/{project_id}/agents/{agent}")
async def rename_agent(
    project_id: str,
    agent: str,
    body: Rename,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
) -> MutationResponse:
    assert_free_agent(store, runs, project_id, agent)
    cmd = RenameAgent(
        project=project_id, agent=agent, name=body.name, guard=partial(runs.assert_no_live_run, project_id)
    )
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/agents/{agent}")
async def delete_agent(
    project_id: str,
    agent: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
) -> MutationResponse:
    assert_free_agent(store, runs, project_id, agent)
    cmd = DeleteAgent(project=project_id, agent=agent, guard=partial(runs.assert_no_live_run, project_id))
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/agents/{agent}/stages")
async def create_stage(
    project_id: str,
    agent: str,
    body: NewStage,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
) -> MutationResponse:
    assert_free_agent(store, runs, project_id, agent)
    cmd = CreateStage(
        project=project_id,
        agent=agent,
        name=body.name,
        after=body.after,
        at_front=body.at_front,
        guard=partial(runs.assert_no_live_run, project_id),
    )
    return await run(store, cmd, author, project_id)


@router.patch("/projects/{project_id}/agents/{agent}/stages/{folder}")
async def rename_stage(
    project_id: str,
    agent: str,
    folder: str,
    body: Rename,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
) -> MutationResponse:
    assert_free_agent(store, runs, project_id, agent)
    cmd = RenameStage(
        project=project_id,
        agent=agent,
        folder=folder,
        name=body.name,
        guard=partial(runs.assert_no_live_run, project_id),
    )
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/agents/{agent}/stages/reorder")
async def reorder_stages(
    project_id: str,
    agent: str,
    body: StageOrder,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
) -> MutationResponse:
    assert_free_agent(store, runs, project_id, agent)
    cmd = ReorderStages(
        project=project_id, agent=agent, order=body.order, guard=partial(runs.assert_no_live_run, project_id)
    )
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/agents/{agent}/stages/{folder}")
async def delete_stage(
    project_id: str,
    agent: str,
    folder: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
) -> MutationResponse:
    assert_free_agent(store, runs, project_id, agent)
    cmd = DeleteStage(
        project=project_id,
        agent=agent,
        folder=folder,
        guard=partial(runs.assert_no_live_run, project_id),
    )
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/agents/{agent}/stages/{folder}/node")
async def place_stage(
    project_id: str,
    agent: str,
    folder: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    """A node for a stage folder that has none. A node moves no folder, so a
    live run does not refuse it. The handler checks the exact names."""
    cmd = PlaceStage(project=project_id, agent=agent, folder=folder)
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/scripts")
async def create_script(
    project_id: str,
    body: NewScript,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = CreateScript(
        project=project_id, owner=body.owner, name=body.name, position=body.position
    )
    return await run(store, cmd, author, project_id)

