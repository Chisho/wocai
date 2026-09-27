"""Test helpers for the project environment (Phase 8C)."""

from __future__ import annotations

from tests.worker_harness import worker_client
from wocai.runtime.environment import EnvironmentManager
from wocai.runtime.runs import RunManager
from wocai.runtime.worker_client import WorkerClient
from wocai.store.commands import Author
from wocai.store.config import ConfigStore
from wocai.store.store import ProjectStore


async def ready_env(store: ProjectStore, project: str) -> None:
    """Sync a test project's environment against the local wheels, so a run
    can start. The default requirements.in resolves offline."""
    manager = EnvironmentManager(
        store=store, worker=worker_client(),
        config=ConfigStore(config_root=store.projects_root.parent / "config"), busy=lambda p: None,
    )
    outcome = await manager.sync(project, update=False, author=Author(kind="user", id="local"))
    assert outcome.ok, outcome.log_tail


def run_managers(
    *,
    store: ProjectStore,
    config: ConfigStore,
    models,
    executor: WorkerClient | None = None,
    emit=None,
) -> tuple[RunManager, EnvironmentManager]:
    """A RunManager and its EnvironmentManager, wired as `main.py` wires
    them: the environment asks the run manager whether the project is busy.
    Both use the session worker unless `executor` names another one for
    the runs."""
    runs: RunManager
    environments = EnvironmentManager(
        store=store, worker=worker_client(), config=config, busy=lambda project: runs.busy(project)
    )
    runs = RunManager(
        store=store, config=config, models=models, executor=executor or worker_client(),
        environments=environments, emit=emit,
    )
    return runs, environments


def run_manager(**kwargs) -> RunManager:
    """`run_managers`, for a test that needs the run manager only."""
    return run_managers(**kwargs)[0]


async def created_env(app, project: str) -> None:
    """Wait for the sync that creating a project over the API starts (R2),
    and check that it made the environment ready."""
    await app.state.environments.wait_idle(project)
    view = await app.state.environments.view(project)
    assert view.state == "ready", view
