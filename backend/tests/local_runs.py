"""The run manager, its script executor and the Assistant service for the
tests, wired as `main.py` wires them: scripts run as local subprocesses of
the venv's Python, and each stage attempt and each Assistant turn is one
start of the fake Copilot (copilot-local design §8.2, §8.3). The `wocai`
command of a stage or a turn reaches the toolset through the exchange of
the attempt (sandbox design §5.1), on the test's own event loop: no server
is needed. The attempt folders are in the config root of the settings
unless a test gives its own `AttemptStore`."""

from __future__ import annotations

from tests.copilot_helpers import VENV_SCRIPTS, fake_command
from wocai.assistant.service import AssistantService
from wocai.assistant.tools import AssistantToolset
from wocai.copilot.runner import CopilotRunner
from wocai.runtime.runs import RunManager
from wocai.runtime.scripts import LocalScriptExecutor
from wocai.settings import load_settings
from wocai.store.attempts import AttemptStore
from wocai.store.config import ConfigStore
from wocai.store.store import ProjectStore
from wocai.store.transcript import Change
from wocai.store.watcher import ProjectWatcher

def local_executor() -> LocalScriptExecutor:
    """The executor of the app, with the venv that the settings name."""
    return LocalScriptExecutor(venv_scripts=load_settings().venv_scripts)


def toolset_changes(toolset: AssistantToolset) -> list[Change]:
    """Every change the toolset made, in order (`marked_changes` without the
    sequence numbers)."""
    return [change for _, change in toolset.marked_changes()]


def attempt_store() -> AttemptStore:
    """The attempt folders in the config root of the settings."""
    return AttemptStore(load_settings().config_root)


def fake_runner(*, sandbox: bool = True) -> CopilotRunner:
    """The fake Copilot, in sandbox mode unless a test of script runs sets
    mode off (SPEC §5: in sandbox mode no script run starts)."""
    return CopilotRunner(command=fake_command(), venv_scripts=VENV_SCRIPTS, sandbox=sandbox)


def run_manager(
    *,
    store: ProjectStore,
    config: ConfigStore,
    attempts: AttemptStore | None = None,
    executor: LocalScriptExecutor | None = None,
    emit=None,
    runner: CopilotRunner | None = None,
) -> RunManager:
    """`runner` is the fake Copilot unless a test gives its own."""
    return RunManager(
        store=store,
        config=config,
        runner=runner or fake_runner(),
        attempts=attempts or attempt_store(),
        executor=executor or local_executor(),
        emit=emit,
    )


def assistant_service(
    *,
    store: ProjectStore,
    config: ConfigStore,
    attempts: AttemptStore | None = None,
    runs: RunManager | None = None,
    emit=None,
    on_status=None,
) -> AssistantService:
    """The Assistant service with the fake Copilot, and a file watcher that
    does not run: a turn reconciles the project at its end through it, as
    in the app. `runs` defaults to a run manager on the same attempt store."""
    attempts = attempts or attempt_store()
    runs = runs or run_manager(store=store, config=config, attempts=attempts)
    service = AssistantService(
        store=store,
        config=config,
        runs=runs,
        runner=fake_runner(),
        attempts=attempts,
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
