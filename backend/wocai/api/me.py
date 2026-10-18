"""The user's own settings (Phase 9, R1, R24): appearance, the
Assistant's model, pins, panel layouts and the app-wide Assistant memory.
Every route is keyed by `author.id` from `current_author()`; no route takes
a user id from the client. Wocai has one user (`local`); the auth seam is
inert (SPEC §16)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from wocai.api.deps import current_author, get_config, get_store, get_user_config
from wocai.store.author import Author
from wocai.store.config import ConfigStore
from wocai.store.paths import validate_project_id
from wocai.store.store import ProjectStore
from wocai.store.user_config import Appearance, ProjectLayout, UserConfigStore, UserSettings

router = APIRouter()


class UserSettingsPatch(BaseModel):
    """An absent field keeps the stored value. `appearance` is replaced
    whole. `assistant_model` sent as null clears it (`model_fields_set`,
    the `context_window` rule)."""

    appearance: Appearance | None = None
    assistant_model: str | None = None


class LayoutView(BaseModel):
    layout: ProjectLayout | None
    """None: no layout is kept, or the kept file is not valid. The shell
    then opens the default layout (RF4)."""


class MemoryText(BaseModel):
    text: str


@router.get("/me/settings")
async def read_my_settings(
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> UserSettings:
    return user_config.settings(author.id)


@router.patch("/me/settings")
async def patch_my_settings(
    body: UserSettingsPatch,
    user_config: UserConfigStore = Depends(get_user_config),
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> UserSettings:
    current = user_config.settings(author.id)
    update: dict = {}
    if body.appearance is not None:
        update["appearance"] = body.appearance
    if "assistant_model" in body.model_fields_set:
        if body.assistant_model is not None:
            config.entry(body.assistant_model)  # 404 rather than a dangling label
        update["assistant_model"] = body.assistant_model
    saved = current.model_copy(update=update)
    user_config.save_settings(author.id, saved)
    return saved


@router.put("/me/pins/{project_id}")
async def pin_project(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> UserSettings:
    """Pinning twice changes nothing; a new pin goes last."""
    store.project_root(project_id)  # 404 for a project that does not exist
    current = user_config.settings(author.id)
    if project_id in current.pins:
        return current
    saved = current.model_copy(update={"pins": [*current.pins, project_id]})
    user_config.save_settings(author.id, saved)
    return saved


@router.delete("/me/pins/{project_id}")
async def unpin_project(
    project_id: str,
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> UserSettings:
    """No 404 for a project that is gone: its pin can still be removed."""
    validate_project_id(project_id)
    current = user_config.settings(author.id)
    if project_id not in current.pins:
        return current
    saved = current.model_copy(update={"pins": [pin for pin in current.pins if pin != project_id]})
    user_config.save_settings(author.id, saved)
    return saved


@router.get("/me/layouts/{project_id}")
async def read_my_layout(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> LayoutView:
    store.project_root(project_id)
    return LayoutView(layout=user_config.layout(author.id, project_id))


@router.put("/me/layouts/{project_id}", status_code=204)
async def write_my_layout(
    project_id: str,
    body: ProjectLayout,
    store: ProjectStore = Depends(get_store),
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> Response:
    store.project_root(project_id)
    user_config.save_layout(author.id, project_id, body)
    return Response(status_code=204)


@router.delete("/me/layouts/{project_id}", status_code=204)
async def delete_my_layout(
    project_id: str,
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> Response:
    """Reset layout (R1): the next GET gives `layout: null`."""
    user_config.delete_layout(author.id, project_id)
    return Response(status_code=204)


@router.get("/me/memory")
async def read_my_memory(
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> MemoryText:
    return MemoryText(text=user_config.read_memory(author.id))


@router.put("/me/memory")
async def write_my_memory(
    body: MemoryText,
    user_config: UserConfigStore = Depends(get_user_config),
    author: Author = Depends(current_author),
) -> MemoryText:
    user_config.write_memory(author.id, body.text)
    return MemoryText(text=user_config.read_memory(author.id))
