import shutil
from pathlib import Path

import pytest

from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    RemoveNode,
    RepointNode,
)
from wocai.store.store import ProjectStore

USER = Author()
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    return store


async def test_a_stage_folder_removed_on_disk_flags_the_node_not_the_app(store):
    """SPEC §12: the canvas never lies, never self-repairs, never crashes."""
    stage_dir = store.project_root("demo") / "agents/extractor/workflow/10-extract"
    # rmtree, not rmdir: the scaffold gave the stage a scripts/ subfolder.
    shutil.rmtree(stage_dir)
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    assert stage.status == "missing"


async def test_a_stage_with_rules_md_intact_is_ok(store):
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    assert stage.status == "ok"


async def test_deleting_only_rules_md_flags_the_stage_missing(store):
    """BUG-002: a stage IS its rules.md (SPEC §2) — losing just that file,
    with the folder (and its scripts/ subfolder) still intact, must report
    the same 'missing' status as losing the whole folder does, so the
    inspector's reconcile panel appears instead of a raw 404."""
    rules_md = store.project_root("demo") / "agents/extractor/workflow/10-extract/rules.md"
    rules_md.unlink()
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    assert stage.status == "missing"


async def test_the_project_still_loads_with_a_missing_node(store):
    shutil.rmtree(store.project_root("demo") / "agents/extractor/workflow/10-extract")
    view = store.get_project("demo")
    assert [n.status for n in view.canvas.nodes if n.type == "stage"] == ["missing"]
    assert [n.status for n in view.canvas.nodes if n.type == "agent"] == ["ok"]


async def test_reconciling_by_dropping_the_node_leaves_the_rest_intact(store):
    shutil.rmtree(store.project_root("demo") / "agents/extractor/workflow/10-extract")
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    await store.apply(RemoveNode(project="demo", node=stage.id), USER)
    view = store.get_project("demo")
    assert [n.type for n in view.canvas.nodes] == ["agent"]
    assert all(n.status == "ok" for n in view.canvas.nodes)


async def test_reconciling_by_repointing_restores_an_ok_status(store):
    root = store.project_root("demo")
    shutil.rmtree(root / "agents/extractor/workflow/10-extract")
    (root / "agents/extractor/workflow/10-renamed").mkdir()
    (root / "agents/extractor/workflow/10-renamed/rules.md").write_text("x", encoding="utf-8")
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    await store.apply(
        RepointNode(
            project="demo", node=stage.id, path="agents/extractor/workflow/10-renamed"
        ),
        USER,
    )
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    assert stage.status == "ok"
