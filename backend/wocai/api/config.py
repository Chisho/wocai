"""The settings routes: the app settings with the Copilot settings
(copilot-local design §9.1), the Copilot check, the sign-in to Copilot
(SPEC §8), and the settings of one agent."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from wocai.api.deps import (
    current_author,
    get_config,
    get_copilot_checker,
    get_copilot_login,
    get_runner,
    get_store,
)
from wocai.api.objects import MutationResponse, run as apply_command
from wocai.copilot.check import CopilotCheck, CopilotChecker
from wocai.copilot.login import CopilotLogin, LoginState
from wocai.copilot.runner import CopilotRunner
from wocai.store.commands import AgentSettings, Author, OutputEntry, UpdateAgentSettings
from wocai.store.config import AppSettings, ConfigStore, CopilotModel
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

router = APIRouter()


class AgentSettingsBody(BaseModel):
    """`agent.json` as the settings route reads and patches it. A PATCH sets
    only the fields it carries; the rest of the file is left as it is.
    `append_output` (R11) adds one entry at the end of the output template;
    it is never sent with `outputs`, and a read gives it as null. `model`
    is the Copilot model of the agent's stages (free text) and
    `time_limit_minutes` the time limit of one stage attempt; null is the
    app default for both."""

    model: CopilotModel | None = None
    time_limit_minutes: int | None = Field(None, gt=0, le=600)
    outputs: list[OutputEntry] = []
    append_output: OutputEntry | None = None


@router.get("/config/app")
async def read_app_settings(config: ConfigStore = Depends(get_config)) -> AppSettings:
    return config.app_settings()


@router.put("/config/app")
async def write_app_settings(
    body: AppSettings,
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> AppSettings:
    """Save the settings. The sandbox mode is not one of them: only a hand
    edit of `app.json` sets it, and the app reads it when it starts (SPEC
    §5). A body that carries `defaults.sandbox` is refused."""
    if body.defaults.sandbox is not None:
        raise PathError(
            "sandbox_setting",
            "The sandbox mode is not a setting of this page. It is set only in app.json, "
            "and the app reads it when it starts.",
        )
    config.save_app_settings(body)
    return config.app_settings()


def no_store(response: Response) -> None:
    """`Cache-Control: no-store` on the answer (SPEC §8): the answers of the
    check and of the sign-in hold the account and the code."""
    response.headers["Cache-Control"] = "no-store"


@router.post("/copilot/check", dependencies=[Depends(no_store)])
async def check_the_copilot(
    runner: CopilotRunner = Depends(get_runner),
    checker: CopilotChecker = Depends(get_copilot_checker),
    author: Author = Depends(current_author),
) -> CopilotCheck:
    """Settings' "Check Copilot" (copilot-local design §9.1): the Copilot
    that the next stage or turn starts, asked for its version only. A call
    that comes while a check runs gets the result of that check. A POST
    (ruling R34, F16): the route starts a process, and the Origin guard
    covers only the methods that write, so a page of another site cannot
    start it."""
    return await checker.check(runner.configured_command())


@router.post("/copilot/login", dependencies=[Depends(no_store)])
async def start_the_sign_in(
    runner: CopilotRunner = Depends(get_runner),
    login: CopilotLogin = Depends(get_copilot_login),
    author: Author = Depends(current_author),
) -> LoginState:
    """The button "Sign in to Copilot" (SPEC §8): start `<copilot> login
    --device-code` and answer when it showed the URL and the code, or
    ended. A call while a sign-in waits gives the state of that one and
    starts nothing; a Cancel during the start answers it with `idle`. A
    POST: the Origin guard refuses it from another site."""
    return await login.start(runner.configured_command())


@router.get("/copilot/login", dependencies=[Depends(no_store)])
async def read_the_sign_in(login: CopilotLogin = Depends(get_copilot_login)) -> LoginState:
    """The state of the sign-in, with the stored account read again."""
    return login.state()


@router.delete("/copilot/login", dependencies=[Depends(no_store)])
async def cancel_the_sign_in(
    login: CopilotLogin = Depends(get_copilot_login),
    author: Author = Depends(current_author),
) -> LoginState:
    """Cancel: the process tree of the sign-in ends, and the state is `idle`."""
    return await login.cancel()


@router.get("/projects/{project_id}/agents/{agent}/settings")
async def read_agent_settings(
    project_id: str, agent: str, store: ProjectStore = Depends(get_store)
) -> AgentSettingsBody:
    settings: AgentSettings = store.agent_settings(project_id, agent)
    return AgentSettingsBody(
        model=settings.model, time_limit_minutes=settings.time_limit_minutes, outputs=settings.outputs
    )


@router.patch("/projects/{project_id}/agents/{agent}/settings")
async def write_agent_settings(
    project_id: str,
    agent: str,
    body: AgentSettingsBody,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = UpdateAgentSettings(
        project=project_id,
        agent=agent,
        **{field: getattr(body, field) for field in body.model_fields_set},
    )
    return await apply_command(store, cmd, author, project_id)
