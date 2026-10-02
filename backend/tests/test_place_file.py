from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import CreateAgent, CreateProject, CreateStage, PlaceFile
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="a"), USER)
    return store


@pytest.mark.parametrize(
    ("path", "node_type"),
    [
        ("files/dropped.csv", "input"),
        ("agents/x/workspace/helper.py", "script"),
        ("agents/x/workflow/10-a/scripts/count.py", "script"),
    ],
)
async def test_a_file_is_placed_by_its_location(store, path, node_type):
    root = store.project_root("demo")
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text("x")
    result = await store.apply(PlaceFile(project="demo", path=path, position=Position(x=5, y=5)), USER)
    node = read_canvas(root).node(result.node_id)
    assert node.type == node_type and node.path == path
    view = store.get_project("demo")
    assert path not in view.not_on_canvas + view.not_declared
    assert store.history("demo").entries[-1].command == "PlaceFile"


@pytest.mark.parametrize("path", ["agents/x/soul.md", "agents/x/workflow/10-a/rules.md", "agents/x/workspace/notes.md"])
async def test_files_that_belong_to_an_object_are_refused(store, path):
    root = store.project_root("demo")
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text("x")
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceFile(project="demo", path=path, position=Position(x=0, y=0)), USER)
    assert exc.value.code == "invalid_name"


@pytest.mark.parametrize("path", ["agents/x/runs/r1/report.md", "agents/x/runs/r1/out/deep.csv"])
async def test_a_run_file_is_refused_and_pointed_at_the_output_template(store, path):
    """D5: what a run produced reaches the canvas through the output
    template, never as a node of its own."""
    root = store.project_root("demo")
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text("x")
    before = read_canvas(root)
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceFile(project="demo", path=path, position=Position(x=0, y=0)), USER)
    assert exc.value.code == "invalid_name"
    assert "output template" in exc.value.message and path in exc.value.message
    assert read_canvas(root) == before


async def test_placing_a_file_twice_is_refused_and_undo_removes_the_node(store):
    root = store.project_root("demo")
    (root / "files" / "d.csv").write_text("x")
    result = await store.apply(PlaceFile(project="demo", path="files/d.csv", position=Position(x=0, y=0)), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceFile(project="demo", path="files/d.csv", position=Position(x=0, y=0)), USER)
    assert exc.value.code == "name_conflict"
    await store.undo("demo", USER)
    assert read_canvas(root).node(result.node_id) is None
    assert (root / "files" / "d.csv").is_file()


async def test_a_nested_file_under_files_can_be_placed_as_an_input(store):
    """BUG-017: the Files panel lists files/ recursively, so a nested file must be placeable."""
    root = store.project_root("demo")
    (root / "files" / "batch").mkdir(parents=True)
    (root / "files" / "batch" / "a.txt").write_text("x", encoding="utf-8")
    result = await store.apply(PlaceFile(project="demo", path="files/batch/a.txt", position=Position(x=0, y=0)), USER)
    node = next(n for n in store.get_project("demo").canvas.nodes if n.id == result.node_id)
    assert node.type == "input" and node.label == "a.txt"
