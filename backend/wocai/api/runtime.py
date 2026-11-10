from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import get_runner, get_settings
from wocai.copilot.runner import CopilotRunner
from wocai.settings import Settings

router = APIRouter()


class RuntimeView(BaseModel):
    """What the frontend needs about this machine and this app: the
    absolute path of the projects root, for the `vscode://file/` links of
    "Open in VS Code" (SPEC §4, copilot-local design §6); the mode of
    Copilot (`sandbox`: true is sandbox mode, read one time when the app
    started); and the version of Copilot CLI that the last sandboxed start
    checked (`copilot_version`, None before the first one) (SPEC §8)."""

    projects_root: str
    sandbox: bool
    copilot_version: str | None


@router.get("/runtime")
async def runtime(
    settings: Settings = Depends(get_settings), runner: CopilotRunner = Depends(get_runner)
) -> RuntimeView:
    return RuntimeView(
        projects_root=str(settings.projects_root.resolve()),
        sandbox=runner.sandbox,
        copilot_version=runner.observed_version,
    )
