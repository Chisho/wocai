from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from wocai.api.deps import (
    current_author,
    get_assistant,
    get_environments,
    get_runs,
    get_store,
    get_user_config,
)
from wocai.api.objects import assert_no_live_run
from wocai.assistant.service import AssistantService
from wocai.runtime.environment import EnvironmentManager
from wocai.runtime.runs import RunManager
from wocai.store.commands import Author, CreateProject, DeleteProject, RenameProject
from wocai.store.paths import PathError
from wocai.store.store import ProjectStatus, ProjectStore, ProjectSummary, ProjectView
from wocai.store.user_config import UserConfigStore

router = APIRouter()


class ProjectName(BaseModel):
    name: str


class ProjectListView(BaseModel):
    projects: list[ProjectSummary]


class ProjectIdView(BaseModel):
    id: str


class ProjectStatusPayload(BaseModel):
    """The `project.status` event's payload (R14), sent on the user topic
    after each `run.changed` and when an Assistant turn starts or ends."""

    project: str
    status: ProjectStatus
    changed_at: str | None


def _refuse_during_sync(environments: EnvironmentManager, project_id: str, *, action: str) -> None:
    """A rename or a delete under a live sync would leave the sync writing
    its pins and its log into a folder that moved or is gone; an export
    would not be one moment of the project. `action` is what the user can
    do after the sync, as a sentence start ("Export it")."""
    if environments.live_mode(project_id) is not None:
        raise PathError(
            "environment_busy",
            f"A sync is running in this project. {action} when the sync has ended.",
        )


def _refuse_during_turn(assistant: AssistantService, project_id: str, *, action: str) -> None:
    """A rename or a delete under a live Assistant turn would leave the
    turn writing its record and its changes into a folder that moved or is
    gone — the same rule as Undo. An export would not be one moment of the
    project. `action` as for `_refuse_during_sync`."""
    if assistant.has_live_turn(project_id):
        raise PathError(
            "turn_in_progress",
            f"The Assistant is still working in this project. {action} when the "
            "turn has ended, or cancel the turn.",
        )


@router.get("/projects")
async def list_projects(
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    assistant: AssistantService = Depends(get_assistant),
) -> ProjectListView:
    """Every project with its status and the time it last changed (R14)."""
    return ProjectListView(
        projects=store.list_projects(runs.held_run_keys(), assistant.live_projects())
    )


@router.post("/projects")
async def create_project(
    body: ProjectName,
    store: ProjectStore = Depends(get_store),
    environments: EnvironmentManager = Depends(get_environments),
    author: Author = Depends(current_author),
) -> ProjectIdView:
    """The new project's first Sync starts in the background, by the
    creator (R2). The answer does not wait for it: its progress comes as
    `environment.*` events, and a failure is a failed log, never an error
    here."""
    result = await store.apply(CreateProject(name=body.name), author)
    environments.start_sync(result.project_id, update=False, author=author)
    return ProjectIdView(id=result.project_id)


@router.get("/projects/{project_id}")
async def get_project(
    project_id: str, store: ProjectStore = Depends(get_store)
) -> ProjectView:
    return store.get_project(project_id)


@router.patch("/projects/{project_id}")
async def rename_project(
    project_id: str,
    body: ProjectName,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
    environments: EnvironmentManager = Depends(get_environments),
    user_config: UserConfigStore = Depends(get_user_config),
    assistant: AssistantService = Depends(get_assistant),
) -> ProjectIdView:
    """The venv of the old name is removed (R9): the venv is not state, and
    the renamed project builds its own at its next Sync or run start. The
    users' pins and layouts of the project follow it (R1), best effort: the
    rename has happened, so a config file that cannot be written is logged
    and is not an error."""
    assert_no_live_run(runs, project_id)
    _refuse_during_sync(environments, project_id, action="Rename or delete it")
    _refuse_during_turn(assistant, project_id, action="Rename or delete it")
    old_root = store.project_root(project_id)
    result = await store.apply(RenameProject(project=project_id, name=body.name), author)
    if result.project_id != project_id:
        await environments.forget(old_root)
        user_config.rename_project(project_id, result.project_id)
    return ProjectIdView(id=result.project_id)


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
    environments: EnvironmentManager = Depends(get_environments),
    user_config: UserConfigStore = Depends(get_user_config),
    assistant: AssistantService = Depends(get_assistant),
) -> Response:
    """The project's venv is removed too (R9), best effort. The users' pins
    and layouts of the project follow it (R1), best effort as well."""
    assert_no_live_run(runs, project_id)
    _refuse_during_sync(environments, project_id, action="Rename or delete it")
    _refuse_during_turn(assistant, project_id, action="Rename or delete it")
    root = store.project_root(project_id)
    await store.apply(DeleteProject(project=project_id), author)
    await environments.forget(root)
    user_config.forget_project(project_id)
    return Response(status_code=204)
