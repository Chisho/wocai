"""Phase 9 Task 4 (R12): MoveFile — rename or move one file. A node on the
file follows it, in the same history entry, and one Undo moves both back."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.run_fixtures import make_run
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateScript,
    CreateStage,
    ImportedFile,
    ImportFiles,
    MoveFile,
    WriteFile,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    await made.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await made.apply(WriteFile(project="demo", path="files/a.txt", text="A"), USER)
    return made


async def test_renaming_an_input_file_moves_its_node_in_one_undoable_entry(store):
    root = store.project_root("demo")
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="in.txt", content=b"I")], place=ORIGIN), USER
    )
    node_id = next(node.id for node in read_canvas(root).nodes if node.type == "input")
    before = len(store.history("demo").entries)
    await store.apply(MoveFile(project="demo", path="files/in.txt", to="files/renamed.txt"), USER)
    assert not (root / "files" / "in.txt").exists()
    assert (root / "files" / "renamed.txt").read_bytes() == b"I"
    assert read_canvas(root).node(node_id).path == "files/renamed.txt"
    entries = store.history("demo").entries
    assert len(entries) == before + 1
    assert entries[-1].command == "MoveFile" and entries[-1].reversible
    assert entries[-1].summary == "renamed files/in.txt to files/renamed.txt"
    await store.undo("demo", USER)
    assert (root / "files" / "in.txt").read_bytes() == b"I"
    assert not (root / "files" / "renamed.txt").exists()
    assert read_canvas(root).node(node_id).path == "files/in.txt"


async def test_a_file_moves_into_a_sub_folder_that_exists(store):
    root = store.project_root("demo")
    (root / "files" / "sub").mkdir()
    await store.apply(MoveFile(project="demo", path="files/a.txt", to="files/sub/a.txt"), USER)
    assert (root / "files" / "sub" / "a.txt").read_text(encoding="utf-8") == "A"


async def test_a_workspace_script_keeps_its_node_when_it_is_renamed_in_its_folder(store):
    root = store.project_root("demo")
    created = await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workspace", name="tool", position=ORIGIN), USER
    )
    await store.apply(
        MoveFile(
            project="demo", path="agents/extractor/workspace/tool.py", to="agents/extractor/workspace/parse.py"
        ),
        USER,
    )
    node = read_canvas(root).node(created.node_id)
    assert (node.type, node.path) == ("script", "agents/extractor/workspace/parse.py")


async def test_a_script_node_cannot_follow_its_file_into_files(store):
    root = store.project_root("demo")
    await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workspace", name="tool", position=ORIGIN), USER
    )
    with pytest.raises(PathError) as exc:
        await store.apply(
            MoveFile(project="demo", path="agents/extractor/workspace/tool.py", to="files/tool.py"), USER
        )
    assert exc.value.code == "invalid_name"
    assert (root / "agents" / "extractor" / "workspace" / "tool.py").is_file()


async def test_a_name_that_exists_is_a_conflict_and_nothing_moves(store):
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="files/b.txt", text="B"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(MoveFile(project="demo", path="files/a.txt", to="files/b.txt"), USER)
    assert exc.value.code == "name_conflict"
    assert (root / "files" / "a.txt").read_text(encoding="utf-8") == "A"
    assert (root / "files" / "b.txt").read_text(encoding="utf-8") == "B"


@pytest.mark.parametrize(
    "path, to",
    [
        ("canvas.json", "files/canvas.json"),
        ("files/a.txt", "history/a.txt"),
        ("files/a.txt", "assistant/a.txt"),
        ("files/a.txt", "canvas.json"),
        ("agents/extractor/soul.md", "files/soul.md"),
        ("agents/extractor/agent.json", "agents/extractor/workspace/agent.json"),
        ("agents/extractor/workflow/10-extract/rules.md", "agents/extractor/workflow/10-extract/old.md"),
        ("agents/extractor/runs/r1/out.txt", "files/out.txt"),
        ("files/a.txt", "agents/extractor/runs/r1/a.txt"),
        ("files/a.txt", "environment/a.txt"),
        ("files/a.txt", "../a.txt"),
        ("files/a.txt", "files/a.txt"),
    ],
)
async def test_a_move_from_or_to_a_place_where_files_are_not_renamed_is_refused(store, path, to):
    await make_run(store, "r1", {"out.txt": "o"})
    with pytest.raises(PathError):
        await store.apply(MoveFile(project="demo", path=path, to=to), USER)
    assert (store.project_root("demo") / "files" / "a.txt").read_text(encoding="utf-8") == "A"


STAGE = "agents/extractor/workflow/10-extract"


@pytest.mark.parametrize("variant", ["RULES.md", "Rules.md"])
async def test_a_case_variant_of_a_stages_rules_is_not_renamed_either(store, variant):
    """On a Windows bind mount `RULES.md` is the stage's `rules.md` (security L4)."""
    root = store.project_root("demo")
    (root / STAGE / variant).write_text("shadow", encoding="utf-8")
    with pytest.raises(PathError) as source:
        await store.apply(MoveFile(project="demo", path=f"{STAGE}/{variant}", to=f"{STAGE}/old.md"), USER)
    assert source.value.code == "invalid_name"
    with pytest.raises(PathError) as target:
        await store.apply(MoveFile(project="demo", path=f"{STAGE}/old.md", to=f"{STAGE}/{variant}"), USER)
    assert target.value.code == "invalid_name"
    assert (root / STAGE / variant).read_text(encoding="utf-8") == "shadow"
    assert (root / STAGE / "rules.md").is_file()


async def test_a_folder_a_missing_file_and_a_missing_target_folder_are_refused(store):
    root = store.project_root("demo")
    (root / "files" / "dir").mkdir()
    with pytest.raises(PathError) as folder:
        await store.apply(MoveFile(project="demo", path="files/dir", to="files/dir2"), USER)
    assert folder.value.code == "invalid_name"
    with pytest.raises(PathError) as missing:
        await store.apply(MoveFile(project="demo", path="files/nope.txt", to="files/b.txt"), USER)
    assert missing.value.code == "not_found"
    with pytest.raises(PathError) as no_parent:
        await store.apply(MoveFile(project="demo", path="files/a.txt", to="files/nope/a.txt"), USER)
    assert no_parent.value.code == "not_found"


@pytest.mark.skipif(os.name != "posix", reason="symlinks; the container run covers this")
async def test_a_link_is_not_moved(store, tmp_path):
    root = store.project_root("demo")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    os.symlink(outside, root / "files" / "out.txt")
    os.symlink(root / "files" / "a.txt", root / "files" / "inner.txt")
    for name in ("out.txt", "inner.txt"):
        with pytest.raises(PathError):
            await store.apply(MoveFile(project="demo", path=f"files/{name}", to=f"files/moved-{name}"), USER)
        assert (root / "files" / name).is_symlink()


async def test_a_move_onto_a_path_another_node_owns_is_refused_even_if_its_file_is_missing(store):
    """A node whose file vanished still owns its path: two nodes on one path
    would let RemoveNode(delete_backing=True) on the stale one delete the
    moved file."""
    root = store.project_root("demo")
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(path="a.csv", content=b"A"), ImportedFile(path="b.csv", content=b"B")],
            place=ORIGIN,
        ),
        USER,
    )
    (root / "files" / "b.csv").unlink()
    nodes_before = [(node.id, node.path) for node in read_canvas(root).nodes]
    entries_before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(MoveFile(project="demo", path="files/a.csv", to="files/b.csv"), USER)
    assert exc.value.code == "name_conflict"
    assert (root / "files" / "a.csv").read_bytes() == b"A"
    assert not (root / "files" / "b.csv").exists()
    assert [(node.id, node.path) for node in read_canvas(root).nodes] == nodes_before
    assert len(store.history("demo").entries) == entries_before


async def test_a_move_of_a_file_with_no_node_onto_a_path_a_node_owns_is_refused(store):
    root = store.project_root("demo")
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="b.csv", content=b"B")], place=ORIGIN), USER
    )
    (root / "files" / "b.csv").unlink()
    entries_before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(MoveFile(project="demo", path="files/a.txt", to="files/b.csv"), USER)
    assert exc.value.code == "name_conflict"
    assert (root / "files" / "a.txt").read_text(encoding="utf-8") == "A"
    assert not (root / "files" / "b.csv").exists()
    assert len(store.history("demo").entries) == entries_before
