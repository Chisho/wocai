from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from wocai.api.deps import (
    current_author,
    get_assistant,
    get_runs,
    get_store,
    get_user_config,
)
from wocai.api.objects import assert_no_live_run
from wocai.assistant.service import AssistantService
from wocai.runtime.runs import RunManager
from wocai.store.commands import Author, CreateProject, DeleteProject, ProjectGuard, RenameProject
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


def _refuse_during_turn(assistant: AssistantService, project_id: str, *, action: str) -> None:
    """A rename or a delete under a live Assistant turn would leave the
    turn writing its record and its changes into a folder that moved or is
    gone — the same rule as Undo. An export would not be one moment of the
    project. `action` is what the user can do after the turn, as a
    sentence start ("Export it")."""
    if assistant.has_live_turn(project_id):
        raise PathError(
            "turn_in_progress",
            f"The Assistant is still working in this project. {action} when the "
            "turn has ended, or cancel the turn.",
        )


def _rename_or_delete_guard(
    runs: RunManager, assistant: AssistantService, project_id: str
) -> ProjectGuard:
    """The check of a project rename or a delete: no run and no turn is live.
    The route does it, and the handler again under the lock."""

    def guard() -> None:
        assert_no_live_run(runs, project_id)
        _refuse_during_turn(assistant, project_id, action="Rename or delete it")

    return guard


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
    author: Author = Depends(current_author),
) -> ProjectIdView:
    result = await store.apply(CreateProject(name=body.name), author)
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
    user_config: UserConfigStore = Depends(get_user_config),
    assistant: AssistantService = Depends(get_assistant),
) -> ProjectIdView:
    """The users' pins and layouts of the project follow it (R1), best
    effort: the rename has happened, so a config file that cannot be
    written is logged and is not an error."""
    guard = _rename_or_delete_guard(runs, assistant, project_id)
    guard()
    result = await store.apply(RenameProject(project=project_id, name=body.name, guard=guard), author)
    if result.project_id != project_id:
        user_config.rename_project(project_id, result.project_id)
    return ProjectIdView(id=result.project_id)


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
    user_config: UserConfigStore = Depends(get_user_config),
    assistant: AssistantService = Depends(get_assistant),
) -> Response:
    """The users' pins and layouts of the project follow it (R1), best
    effort."""
    guard = _rename_or_delete_guard(runs, assistant, project_id)
    guard()
    await store.apply(DeleteProject(project=project_id, guard=guard), author)
    user_config.forget_project(project_id)
    return Response(status_code=204)
