from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Request
from starlette.requests import HTTPConnection

from wocai.assistant.service import AssistantService
from wocai.copilot.check import CopilotChecker
from wocai.copilot.login import CopilotLogin
from wocai.copilot.runner import CopilotRunner
from wocai.hub import EventHub
from wocai.runtime.runs import RunManager
from wocai.settings import Settings
from wocai.store.commands import Author
from wocai.store.config import ConfigStore
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore

if TYPE_CHECKING:
    # The tickets' module includes this one: a run-time import would be a loop.
    from wocai.api.transfer import ExportTickets


def current_author() -> Author:
    """The auth seam (SPEC §9): built, inert. v1 is always the local user."""
    return Author(kind="user", id="local")


def get_store(request: Request) -> ProjectStore:
    # Request-only, deliberately: no WebSocket route needs the store today.
    # If one ever does, widen this to HTTPConnection as get_hub already is —
    # a Request parameter cannot resolve in a WebSocket scope.
    return request.app.state.store


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_config(request: Request) -> ConfigStore:
    return request.app.state.config


def get_user_config(request: Request) -> UserConfigStore:
    """The per-user config store (R1). A route keys it with `author.id`
    from `current_author()`, never with an id the client sends."""
    return request.app.state.user_config


def get_runner(request: Request) -> CopilotRunner:
    """The one Copilot runner of the stages and the turns."""
    return request.app.state.runner


def get_copilot_checker(request: Request) -> CopilotChecker:
    """The Copilot check of Settings: one at a time for the app."""
    return request.app.state.copilot_checker


def get_copilot_login(request: Request) -> CopilotLogin:
    """The sign-in to Copilot: one at a time for the app."""
    return request.app.state.copilot_login


def get_runs(request: Request) -> RunManager:
    return request.app.state.runs


def get_assistant(request: Request) -> AssistantService:
    return request.app.state.assistant


def get_exports(request: Request) -> ExportTickets:
    """The export tickets (Pass 5, M2): app memory, not state."""
    return request.app.state.exports


def get_hub(connection: HTTPConnection) -> EventHub:
    """Typed as HTTPConnection, the common base of Request and WebSocket.

    A `Request` parameter cannot be resolved in a WebSocket scope — FastAPI
    injects a `WebSocket` there — so asking for one makes every /ws connection
    fail at dependency resolution before the handler ever runs.
    """
    return connection.app.state.hub
