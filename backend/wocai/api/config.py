from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

from wocai.api.deps import current_author, get_config, get_models, get_store, get_user_config
from wocai.api.objects import MutationResponse, run as apply_command
from wocai.models.manager import ModelManager, TestConnectionResult
from wocai.models.types import ModelError
from wocai.store.commands import AgentSettings, Author, Budgets, OutputEntry, UpdateAgentSettings
from wocai.store.config import (
    REASONING_EFFORT_PATTERN,
    AppSettings,
    ConfigStore,
    ModelEntry,
    ModelView,
    Prices,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore

router = APIRouter()


class ModelRequest(BaseModel):
    """What a client may send. `api_key` is write-only: it exists here and in
    no response model anywhere in the app.

    On PATCH, an ABSENT `api_key` means "keep the stored one" — distinguished
    from an explicit null by `model_fields_set`, because a UI that renders the
    masked view and submits the form back must not blank the key it was never
    shown. `context_window` (R12), `prices` (Phase 9, R3) and
    `reasoning_effort` (CR-014) follow the same rule: absent keeps the stored
    value, an explicit null clears it. `send_reasoning` is a plain flag:
    absent keeps it (null is the same as absent).
    """

    label: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    api_key_file: str | None = None
    temperature: float | None = Field(None, allow_inf_nan=False)
    max_tokens: int | None = None
    context_window: int | None = Field(None, ge=1024)
    prices: Prices | None = None
    send_reasoning: bool | None = None
    reasoning_effort: str | None = Field(None, pattern=REASONING_EFFORT_PATTERN)


class AgentSettingsBody(BaseModel):
    """`agent.json` as the settings route reads and patches it. A PATCH sets
    only the fields it carries; the rest of the file is left as it is.
    `append_output` (R11) adds one entry at the end of the output template;
    it is never sent with `outputs`, and a read gives it as null."""

    model: str | None = None
    budgets: Budgets = Budgets()
    outputs: list[OutputEntry] = []
    append_output: OutputEntry | None = None


class ModelListView(BaseModel):
    models: list[ModelView]


@router.get("/config/models")
async def list_models(config: ConfigStore = Depends(get_config)) -> ModelListView:
    return ModelListView(models=config.list_models())


@router.post("/config/models", response_model=ModelView)
async def create_model(
    body: ModelRequest,
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> ModelView:
    for field in ("label", "base_url", "model"):
        if getattr(body, field) is None:
            raise PathError("invalid_name", f"A model needs a {field.replace('_', ' ')}")
    optional = {
        key: value
        for key, value in (
            ("temperature", body.temperature),
            ("max_tokens", body.max_tokens),
            ("send_reasoning", body.send_reasoning),
        )
        if value is not None
    }
    entry = ModelEntry(
        label=body.label,
        base_url=body.base_url,
        model=body.model,
        api_key=body.api_key,
        api_key_file=body.api_key_file,
        context_window=body.context_window,
        prices=body.prices,
        reasoning_effort=body.reasoning_effort,
        **optional,
    )
    config.save_model(entry)
    return config.view(entry.label)


@router.patch("/config/models/{label}", response_model=ModelView)
async def update_model(
    label: str,
    body: ModelRequest,
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> ModelView:
    if body.label is not None and body.label != label:
        # Every agent.json references a model BY LABEL. Renaming here would
        # silently orphan them all, so the rename is refused rather than
        # half-supported; delete and recreate is the honest path.
        raise PathError("invalid_name", "A model's label cannot be changed")
    existing = config.entry(label)
    sent = body.model_fields_set
    updated = existing.model_copy(
        update={
            field: getattr(body, field)
            for field in ("base_url", "model", "temperature", "max_tokens", "send_reasoning")
            if field in sent and getattr(body, field) is not None
        }
    )
    if "api_key" in sent or "api_key_file" in sent:
        # A key source was named, so it replaces the old one wholesale —
        # merging one field alone would trip the exactly-one-source check.
        updated = updated.model_copy(
            update={"api_key": body.api_key, "api_key_file": body.api_key_file}
        )
    nullable = {
        field: getattr(body, field)
        for field in ("context_window", "prices", "reasoning_effort")
        if field in sent
    }
    if nullable:
        # Copied whole, null included (R12, R3, CR-014): a field that is present
        # with an explicit null clears the stored value, the way the key
        # field already does above.
        updated = updated.model_copy(update=nullable)
    config.save_model(updated)
    return config.view(label)


@router.delete("/config/models/{label}", status_code=204)
async def delete_model(
    label: str,
    replacement: str | None = None,
    config: ConfigStore = Depends(get_config),
    user_config: UserConfigStore = Depends(get_user_config),
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> Response:
    config.entry(label)  # 404 before anything else if it does not exist
    agents = store.agents_using_model(label)
    assistant_users = user_config.users_of_model(label)

    if (agents or assistant_users) and replacement is None:
        detail = ", ".join(
            [*agents, *(f"the Assistant's model of {user}" for user in assistant_users)]
        )
        raise PathError(
            "model_in_use", f"{label!r} is still in use — choose a replacement model"
        ).with_detail(detail)

    if replacement is not None:
        if replacement == label:
            raise PathError("invalid_name", "The replacement must be a different model")
        config.entry(replacement)  # 404 if the replacement is not real
        for agent in agents:
            project_id, slug = agent.split("/", 1)
            # Only the model: the budgets and the output template stay as
            # the file holds them.
            await store.apply(
                UpdateAgentSettings(project=project_id, agent=slug, model=replacement),
                author,
            )
        for user in assistant_users:
            # R2, RF5: each user's Assistant moves to the replacement, as
            # each agent does.
            current = user_config.settings(user)
            user_config.save_settings(user, current.model_copy(update={"assistant_model": replacement}))

    config.delete_model(label)
    return Response(status_code=204)


@router.post("/config/models/{label}/test")
async def test_model(
    label: str,
    models: ModelManager = Depends(get_models),
    author: Author = Depends(current_author),
) -> TestConnectionResult:
    try:
        return await models.test_connection(label)
    except ModelError as exc:
        # A provider failure is not the client's mistake and not our bug: 502.
        # The message is the adapter's, which already points at model settings
        # for an auth failure (SPEC §12) and never contains the key.
        raise PathError("model_unreachable", exc.message).with_detail(exc.kind) from exc


@router.get("/config/app")
async def read_app_settings(config: ConfigStore = Depends(get_config)) -> AppSettings:
    return config.app_settings()


@router.put("/config/app")
async def write_app_settings(
    body: AppSettings,
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> AppSettings:
    conflict = body.defaults.compaction_conflict()
    if conflict is not None:
        # The rule runs at save, not at load: Settings must open on an
        # app.json that breaks it. The 422 names the field, not the values.
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "defaults", "compaction"),
                    "msg": conflict,
                    "input": None,
                }
            ]
        )
    config.save_app_settings(body)
    return config.app_settings()


@router.get("/projects/{project_id}/agents/{agent}/settings")
async def read_agent_settings(
    project_id: str, agent: str, store: ProjectStore = Depends(get_store)
) -> AgentSettingsBody:
    settings: AgentSettings = store.agent_settings(project_id, agent)
    return AgentSettingsBody(
        model=settings.model, budgets=settings.budgets, outputs=settings.outputs
    )


@router.patch("/projects/{project_id}/agents/{agent}/settings")
async def write_agent_settings(
    project_id: str,
    agent: str,
    body: AgentSettingsBody,
    store: ProjectStore = Depends(get_store),
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> MutationResponse:
    if body.model is not None:
        # Fail closed at the boundary: an agent pointing at a model that does
        # not exist would only surface at Run, as a confusing mid-flight error.
        config.entry(body.model)
    cmd = UpdateAgentSettings(
        project=project_id,
        agent=agent,
        **{field: getattr(body, field) for field in body.model_fields_set},
    )
    return await apply_command(store, cmd, author, project_id)
