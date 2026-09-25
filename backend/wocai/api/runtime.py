from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import get_settings
from wocai.settings import Settings

router = APIRouter()


class RuntimeView(BaseModel):
    """What the frontend needs for "Open in VS Code" (Phase 8A, SPEC §4):
    the container to attach to, and the projects root as the container sees
    it. `container_name` is None when the app does not run in Docker."""

    container_name: str | None
    projects_root: str


@router.get("/runtime")
async def runtime(settings: Settings = Depends(get_settings)) -> RuntimeView:
    return RuntimeView(
        container_name=settings.container_name,
        projects_root=settings.projects_root.as_posix(),
    )
