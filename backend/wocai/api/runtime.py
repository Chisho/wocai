from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import get_settings
from wocai.settings import Settings

router = APIRouter()


class RuntimeView(BaseModel):
    """What the frontend needs for "Open in VS Code" (SPEC §4,
    copilot-local design §6): the absolute path of the projects root on
    this machine, for the `vscode://file/` links."""

    projects_root: str


@router.get("/runtime")
async def runtime(settings: Settings = Depends(get_settings)) -> RuntimeView:
    return RuntimeView(projects_root=str(settings.projects_root.resolve()))
