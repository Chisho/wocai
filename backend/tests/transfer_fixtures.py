"""Shared fixture of the export and import tests (Pass 5): a store with the
project `demo`, its agent `x` and the stage `a`, all made through the
store's own commands. A test imports `demo` and writes extra files straight
to disk, under `store.project_root("demo")`. The store's export area is
`tmp_path / "exports"`. `exported_demo_zip` is the bytes of a real export of
`demo`, made with `store.export_snapshot`."""

from __future__ import annotations

from pathlib import Path

import pytest

from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateStage
from wocai.store.keyscan import KeyScanner
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def demo(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root, exports_root=tmp_path / "exports")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="a"), USER)
    return store


async def export_zip(store: ProjectStore, project_id: str = "demo") -> bytes:
    """The bytes of a real export of `project_id`. The temp file is removed."""
    snap = await store.export_snapshot(project_id, KeyScanner([]), app_version="0.1.0")
    try:
        with store.exports.open(snap.name) as handle:
            return handle.read()
    finally:
        store.exports.remove(snap.name)


@pytest.fixture
async def exported_demo_zip(demo: ProjectStore) -> bytes:
    return await export_zip(demo)
