"""The run manager and its script executor for the tests, wired as `main.py`
wires them: scripts run as local subprocesses of the venv's Python
(copilot-local design §8.2)."""

from __future__ import annotations

from wocai.runtime.runs import RunManager
from wocai.runtime.scripts import LocalScriptExecutor
from wocai.settings import load_settings
from wocai.store.config import ConfigStore
from wocai.store.store import ProjectStore


def local_executor() -> LocalScriptExecutor:
    """The executor of the app, with the venv that the settings name."""
    return LocalScriptExecutor(venv_scripts=load_settings().venv_scripts)


def run_manager(
    *,
    store: ProjectStore,
    config: ConfigStore,
    models,
    executor: LocalScriptExecutor | None = None,
    emit=None,
) -> RunManager:
    return RunManager(
        store=store, config=config, models=models, executor=executor or local_executor(), emit=emit
    )
