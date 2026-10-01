"""Phase 9 Task 3: the project view's two lists (SPEC §4, the Files panel's
marks) — "Not on canvas" (a file under files/ that no node shows) and "Not
declared" (a file of an agent's latest run of each kind that nothing
declares)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.run_fixtures import make_run
from wocai.store.canvas import Canvas, Node, Position, write_canvas
from wocai.store.commands import Author, CreateAgent, CreateProject, UpdateAgentSettings
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def demo(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


@pytest.fixture
async def agent(demo: ProjectStore) -> None:
    await demo.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await demo.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "report.md"}]), USER
    )


async def test_a_file_in_files_that_no_node_shows_is_not_on_canvas_only(demo):
    root = demo.project_root("demo")
    (root / "files" / "placed.txt").write_text("a", encoding="utf-8")
    (root / "files" / "loose.txt").write_text("b", encoding="utf-8")
    (root / "files" / "deep").mkdir()
    (root / "files" / "deep" / "x.txt").write_text("c", encoding="utf-8")
    write_canvas(root, Canvas(nodes=[Node(id="n_1", type="input", path="files/placed.txt")]))
    view = demo.get_project("demo")
    assert view.not_on_canvas == ["files/deep/x.txt", "files/loose.txt"]
    assert view.not_declared == []


async def test_an_undeclared_file_of_the_latest_run_is_not_declared_only(demo, agent):
    await make_run(
        demo, "r1", {"report.md": "one", "items.csv": "a", "scratch.py": "x"}, declared=("items.csv",)
    )
    view = demo.get_project("demo")
    assert view.not_declared == ["agents/extractor/runs/r1/scratch.py"]
    assert view.not_on_canvas == []


async def test_a_temp_name_is_in_neither_list(demo, agent):
    root = demo.project_root("demo")
    (root / "files" / ".notes.md.tmp").write_text("x", encoding="utf-8")
    (root / "files" / "draft.md~").write_text("x", encoding="utf-8")
    await make_run(demo, "r1", {"report.md": "one", "half.csv.tmp": "x"})
    view = demo.get_project("demo")
    assert view.not_on_canvas == []
    assert view.not_declared == []


async def test_the_view_has_no_unplaced_field(demo):
    assert "unplaced" not in demo.get_project("demo").model_dump()
