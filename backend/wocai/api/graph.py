from __future__ import annotations

from functools import partial

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import current_author, get_runs, get_store
from wocai.api.objects import MutationResponse, assert_no_live_run, run
from wocai.store.canvas import EdgeType, Position
from wocai.store.commands import (
    Author,
    Connect,
    Disconnect,
    MoveNode,
    PlaceFile,
    RemoveNode,
    RepointNode,
)
from wocai.runtime.runs import RunManager
from wocai.store.paths import PathError, agent_of
from wocai.store.store import ProjectStore

router = APIRouter()


class NodePatch(BaseModel):
    position: Position | None = None
    path: str | None = None


class NewEdge(BaseModel):
    source: str
    target: str
    type: EdgeType


class PlaceRequest(BaseModel):
    path: str
    position: Position


@router.patch("/projects/{project_id}/nodes/{node_id}")
async def patch_node(
    project_id: str,
    node_id: str,
    body: NodePatch,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    # Reject an ambiguous patch outright rather than silently preferring one
    # field: the Assistant drives this same route in Phase 3, and an LLM
    # caller over-supplying both fields is likely, not hypothetical.
    # Silently preferring `path` would turn an intended *move* into a
    # surprising, hard-to-debug *repoint* — fail closed instead, matching
    # how the rest of this codebase treats ambiguous input.
    if body.path is not None and body.position is not None:
        raise PathError(
            "invalid_name",
            "A node patch carries a position or a path, not both — say which you mean",
        )
    if body.path is not None:
        cmd = RepointNode(project=project_id, node=node_id, path=body.path)
    elif body.position is not None:
        cmd = MoveNode(project=project_id, node=node_id, position=body.position)
    else:
        raise PathError("invalid_name", "A node patch must carry a position or a path")
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/nodes/{node_id}")
async def remove_node(
    project_id: str,
    node_id: str,
    delete_backing: bool = False,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> MutationResponse:
    if delete_backing:
        # Removing a node from the canvas is harmless mid-run, but deleting its
        # backing folder is not: this is the one route that can rmtree
        # `agents/<a>/` out from under a live run, which is what delta K's
        # guard exists to prevent. The other structural routes are guarded in
        # objects.py; this one reaches the same folders by node id.
        node = next(
            (n for n in store.get_project(project_id).canvas.nodes if n.id == node_id), None
        )
        agent = agent_of(node.path) if node is not None else None
        if agent is not None:
            assert_no_live_run(runs, project_id, agent)
    cmd = RemoveNode(
        project=project_id,
        node=node_id,
        delete_backing=delete_backing,
        guard=partial(runs.assert_no_live_run, project_id),
    )
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/nodes")
async def place_file(
    project_id: str,
    body: PlaceRequest,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = PlaceFile(project=project_id, path=body.path, position=body.position)
    return await run(store, cmd, author, project_id)


@router.post("/projects/{project_id}/edges")
async def connect(
    project_id: str,
    body: NewEdge,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = Connect(project=project_id, source=body.source, target=body.target, type=body.type)
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/edges/{edge_id}")
async def disconnect(
    project_id: str,
    edge_id: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = Disconnect(project=project_id, edge=edge_id)
    return await run(store, cmd, author, project_id)
