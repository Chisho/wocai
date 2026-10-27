"""The run manager, its script executor and the Assistant service for the
tests, wired as `main.py` wires them: scripts run as local subprocesses of
the venv's Python, and each stage attempt and each Assistant turn is one
start of the fake Copilot (copilot-local design §8.2, §8.3).

A test whose stages or turns must reach the app with `wocai` gives the
tokens of a `call_server` and its URL; with the default URL no `wocai` call
reaches an app, and a stage ends `no_result`."""

from __future__ import annotations

from tests.copilot_helpers import VENV_SCRIPTS, fake_command
from wocai.assistant.service import AssistantService
from wocai.assistant.tools import AssistantToolset
from wocai.copilot.runner import CopilotRunner
from wocai.copilot.tokens import TokenRegistry
from wocai.runtime.runs import RunManager
from wocai.runtime.scripts import LocalScriptExecutor
from wocai.settings import load_settings
from wocai.store.config import ConfigStore
from wocai.store.store import ProjectStore
from wocai.store.transcript import Change
from wocai.store.watcher import ProjectWatcher

NO_APP_URL = "http://127.0.0.1:9"
"""A base URL where no app listens (port 9 is the discard port)."""


def local_executor() -> LocalScriptExecutor:
    """The executor of the app, with the venv that the settings name."""
    return LocalScriptExecutor(venv_scripts=load_settings().venv_scripts)


def toolset_changes(toolset: AssistantToolset) -> list[Change]:
    """Every change the toolset made, in order (`marked_changes` without the
    sequence numbers)."""
    return [change for _, change in toolset.marked_changes()]


def fake_runner() -> CopilotRunner:
    return CopilotRunner(command=fake_command(), venv_scripts=VENV_SCRIPTS)


def run_manager(
    *,
    store: ProjectStore,
    config: ConfigStore,
    tokens: TokenRegistry | None = None,
    base_url: str = NO_APP_URL,
    executor: LocalScriptExecutor | None = None,
    emit=None,
    runner: CopilotRunner | None = None,
) -> RunManager:
    """`runner` is the fake Copilot unless a test gives its own."""
    return RunManager(
        store=store,
        config=config,
        runner=runner or fake_runner(),
        tokens=tokens or TokenRegistry(),
        base_url=base_url,
        executor=executor or local_executor(),
        emit=emit,
    )


def assistant_service(
    *,
    store: ProjectStore,
    config: ConfigStore,
    tokens: TokenRegistry,
    base_url: str = NO_APP_URL,
    runs: RunManager | None = None,
    emit=None,
    on_status=None,
) -> AssistantService:
    """The Assistant service with the fake Copilot, and a file watcher that
    does not run: a turn reconciles the project at its end through it, as
    in the app. `runs` defaults to a run manager on the same tokens and URL."""
    runs = runs or run_manager(store=store, config=config, tokens=tokens, base_url=base_url)
    service = AssistantService(
        store=store,
        config=config,
        runs=runs,
        runner=fake_runner(),
        tokens=tokens,
        base_url=base_url,
        reconcile=lambda project: watcher.reconcile_project(project),
        emit=emit,
        on_status=on_status,
    )
    watcher = ProjectWatcher(
        store=store,
        projects_root=store.projects_root,
        live_run_for=lambda project, agent: runs.active_run_for(project, agent),
        live_runs=runs.live_run_ids,
        live_turn_for=service.live_turn_for,
        force_polling=False,
        poll_ms=200,
    )
    return service
