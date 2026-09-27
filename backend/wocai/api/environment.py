"""The project environment's routes (Phase 8C): its state, Sync and Update,
and the removal of a log. The logic is in `EnvironmentManager`; these
routes only bind it to HTTP."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import current_author, get_environments, get_store
from wocai.runtime.environment import EnvironmentManager, EnvironmentView
from wocai.store.commands import Author, DeleteEnvironmentLog
from wocai.store.store import ProjectStore

router = APIRouter()


class SyncBody(BaseModel):
    update: bool = False
    """False: Sync (the pins move only when requirements.in needs it).
    True: Update (every pin moves to the newest allowed version)."""


@router.get("/projects/{project_id}/environment")
async def get_environment(
    project_id: str, environments: EnvironmentManager = Depends(get_environments)
) -> EnvironmentView:
    return await environments.view(project_id)


@router.post("/projects/{project_id}/environment/sync")
async def sync_environment(
    project_id: str,
    body: SyncBody,
    environments: EnvironmentManager = Depends(get_environments),
    author: Author = Depends(current_author),
) -> EnvironmentView:
    """Start a Sync or an Update and answer at once: the view says
    `syncing`. The log lines and the end state come as
    `environment.line` and `environment.changed` events."""
    environments.start_sync(project_id, update=body.update, author=author)
    return await environments.view(project_id)


@router.delete("/projects/{project_id}/environment/logs/{name}")
async def delete_environment_log(
    project_id: str,
    name: str,
    store: ProjectStore = Depends(get_store),
    environments: EnvironmentManager = Depends(get_environments),
    author: Author = Depends(current_author),
) -> EnvironmentView:
    await store.apply(DeleteEnvironmentLog(project=project_id, name=name), author)
    return await environments.view(project_id)
