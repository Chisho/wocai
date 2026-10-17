"""Shared fixture of the export and import tests (Pass 5): a store with the
project `demo`, its agent `x` and the stage `a`, all made through the
store's own commands. A test imports `demo` and writes extra files straight
to disk, under `store.project_root("demo")`."""

from __future__ import annotations

from pathlib import Path

import pytest

from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateStage
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def demo(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="a"), USER)
    return store
