"""Test helpers for the project environment (Phase 8C)."""

from __future__ import annotations

from tests.worker_harness import worker_client
from wocai.runtime.environment import EnvironmentManager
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
