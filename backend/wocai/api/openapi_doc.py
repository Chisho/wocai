"""The OpenAPI document the app serves at `/openapi.json` and
`wocai.api.schema` dumps to `backend/openapi.json` — one function makes both
(`install_openapi`).

It is FastAPI's own document plus a few extra `components.schemas` entries:
the shapes `wocai.hub` and `wocai.main` broadcast over the WebSocket that no
HTTP route returns directly, so the frontend's generated types can name them
too. A payload a route already returns — `canvas.changed` is a
`ProjectView` (`GET /projects/{id}`), `run.changed` a `RunView` (the run
routes), `assistant.changed` a `TurnView` (the turn routes),
`environment.changed` an `EnvironmentView` (the environment routes) — is
already in the document through that route and is not duplicated here.
`project.status` (`ProjectStatusPayload`, on the user topic) is one of the
extra models.
"""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

from wocai.api.history import HistoryCursorView
from wocai.api.projects import ProjectStatusPayload
from wocai.store.author import Author
from wocai.store.history import EntryView


class FileChangedPayload(BaseModel):
    """The `file.changed` event's payload (`main.py`'s `on_change`): one path
    from `CommandResult.changed_paths` or `refreshed`, broadcast once per path."""

    path: str


class HistoryChangedPayload(BaseModel):
    """The `history.changed` event's payload: the entry `apply` just appended
    and the cursor it leaves behind — `None` only for a partial entry's own
    announcement path, never for an ordinary mutation."""

    entry: EntryView | None
    cursor: HistoryCursorView


class EnvironmentLinePayload(BaseModel):
    """The `environment.line` event's payload: one line of a live sync's
    log, redacted, as it comes."""

    line: str


class ProjectDeletedPayload(BaseModel):
    """The `project.deleted` event's payload: empty — the project is gone,
    there is nothing left to describe."""


class WsEvent(BaseModel):
    """The envelope every WebSocket frame arrives in (`EventHub.broadcast`).
    Built by hand there, not through this model — it exists so the schema
    names the envelope's shape; `payload`'s own shape depends on `type` and
    is one of the models above or a route's response model."""

    type: str
    seq: int
    payload: dict
    author: Author


# Every model above: the ones no route returns directly, added to the schema
# below. A name a route already registered (`ProjectView`, `RunView`,
# `TurnView`, and anything one of these nests, like `EntryView`) is left as
# that route defined it — `setdefault` only fills in what is missing.
_EXTRA_MODELS = (
    EnvironmentLinePayload,
    FileChangedPayload,
    HistoryChangedPayload,
    ProjectDeletedPayload,
    ProjectStatusPayload,
    WsEvent,
)


def install_openapi(app: FastAPI) -> None:
    """Make `app.openapi()` give FastAPI's document plus `_EXTRA_MODELS`'s
    component schemas, built once and kept.

    Each extra model is asked for its own schema with FastAPI's own
    `ref_template`, so a nested reference (`WsEvent.author` -> `Author`,
    `HistoryChangedPayload.cursor` -> `HistoryCursorView`) points at the same
    `#/components/schemas/...` entry the rest of the document uses.
    """
    plain = app.openapi
    built: dict | None = None

    def openapi() -> dict:
        nonlocal built
        if built is None:
            built = _complete(plain())
        return built

    app.openapi = openapi  # type: ignore[method-assign]


def _complete(schema: dict) -> dict:
    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    for model in _EXTRA_MODELS:
        component = model.model_json_schema(ref_template="#/components/schemas/{model}")
        for name, definition in component.pop("$defs", {}).items():
            schemas.setdefault(name, definition)
        schemas.setdefault(model.__name__, component)
    # The 422 handler in `main.py` sends `loc`, `msg` and `type` of each
    # error and never `input` or `ctx`; the document says the same.
    for unsent in ("input", "ctx"):
        schemas["ValidationError"]["properties"].pop(unsent, None)
    return schema
