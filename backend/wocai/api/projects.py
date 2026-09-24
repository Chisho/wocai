from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from wocai.api.deps import current_author, get_runs, get_store
from wocai.store.commands import Author, CreateProject, DeleteProject, RenameProject
from wocai.api.objects import assert_no_live_run
from wocai.runtime.runs import RunManager
from wocai.store.store import ProjectStore, ProjectSummary, ProjectView

router = APIRouter()


class ProjectName(BaseModel):
    name: str


class ProjectListView(BaseModel):
    projects: list[ProjectSummary]


class ProjectIdView(BaseModel):
    id: str


@router.get("/projects")
async def list_projects(store: ProjectStore = Depends(get_store)) -> ProjectListView:
    return ProjectListView(projects=store.list_projects())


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
) -> ProjectIdView:
    assert_no_live_run(runs, project_id)
    result = await store.apply(RenameProject(project=project_id, name=body.name), author)
    return ProjectIdView(id=result.project_id)


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
    runs: RunManager = Depends(get_runs),
) -> Response:
    assert_no_live_run(runs, project_id)
    await store.apply(DeleteProject(project=project_id), author)
    return Response(status_code=204)
