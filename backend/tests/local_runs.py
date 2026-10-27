"""The run manager and its script executor for the tests, wired as `main.py`
wires them: scripts run as local subprocesses of the venv's Python, and each
stage attempt is one start of the fake Copilot (copilot-local design §8.2).

A test whose stages must reach `wocai finish-stage` gives the run manager
the tokens of a `call_server` and its URL; with the default URL no `wocai`
call reaches an app, and a stage ends `no_result`."""

from __future__ import annotations

from tests.copilot_helpers import VENV_SCRIPTS, fake_command
from wocai.copilot.runner import CopilotRunner
from wocai.copilot.tokens import TokenRegistry
from wocai.runtime.runs import RunManager
from wocai.runtime.scripts import LocalScriptExecutor
from wocai.settings import load_settings
from wocai.store.config import ConfigStore
from wocai.store.store import ProjectStore

NO_APP_URL = "http://127.0.0.1:9"
"""A base URL where no app listens (port 9 is the discard port)."""


def local_executor() -> LocalScriptExecutor:
    """The executor of the app, with the venv that the settings name."""
    return LocalScriptExecutor(venv_scripts=load_settings().venv_scripts)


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
