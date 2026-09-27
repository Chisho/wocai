from pathlib import Path

import pytest

from wocai.store.commands import Author, CreateProject, DeleteProject, RenameProject
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    return ProjectStore(projects_root=root)


async def test_creating_a_project_scaffolds_its_folder(store):
    result = await store.apply(CreateProject(name="Req Extractor"), USER)
    assert result.project_id == "req-extractor"
    root = store.projects_root / "req-extractor"
    assert sorted(p.name for p in root.iterdir()) == [
        "agents",
        "canvas.json",
        "environment",
        "files",
        "history",
    ]


async def test_creating_a_project_twice_conflicts(store):
    await store.apply(CreateProject(name="demo"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(CreateProject(name="demo"), USER)
    assert exc.value.code == "name_conflict"


async def test_listing_projects_returns_them_sorted(store):
    await store.apply(CreateProject(name="beta"), USER)
    await store.apply(CreateProject(name="alpha"), USER)
    assert [p.id for p in store.list_projects()] == ["alpha", "beta"]


async def test_listing_ignores_stray_files_next_to_projects(store):
    await store.apply(CreateProject(name="alpha"), USER)
    (store.projects_root / "README.txt").write_text("hi", encoding="utf-8")
    assert [p.id for p in store.list_projects()] == ["alpha"]


async def test_renaming_a_project_renames_its_folder(store):
    await store.apply(CreateProject(name="old"), USER)
    result = await store.apply(RenameProject(project="old", name="New Name"), USER)
    assert result.project_id == "new-name"
    assert (store.projects_root / "new-name").is_dir()
    assert not (store.projects_root / "old").exists()


async def test_renaming_onto_an_existing_project_conflicts(store):
    await store.apply(CreateProject(name="a"), USER)
    await store.apply(CreateProject(name="b"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(RenameProject(project="a", name="b"), USER)
    assert exc.value.code == "name_conflict"


async def test_deleting_a_project_removes_its_folder(store):
    await store.apply(CreateProject(name="doomed"), USER)
    await store.apply(DeleteProject(project="doomed"), USER)
    assert not (store.projects_root / "doomed").exists()


async def test_deleting_a_project_that_does_not_exist_is_not_found(store):
    with pytest.raises(PathError) as exc:
        await store.apply(DeleteProject(project="ghost"), USER)
    assert exc.value.code == "not_found"


@pytest.mark.parametrize("bad", ["../escape", "a/b", "..", "con"])
async def test_a_project_id_may_not_escape_the_projects_root(store, bad):
    with pytest.raises(PathError):
        await store.apply(DeleteProject(project=bad), USER)


def test_a_command_declares_the_projects_it_locks():
    """Lifecycle and canvas commands must share one lock keyspace, or a delete
    could interleave with a canvas transaction on the same project."""
    assert CreateProject(name="Req Extractor").locked_projects() == ("req-extractor",)
    assert DeleteProject(project="demo").locked_projects() == ("demo",)


def test_renaming_locks_both_ends_of_the_rename():
    assert RenameProject(project="old", name="New Name").locked_projects() == (
        "old",
        "new-name",
    )


async def test_lifecycle_and_canvas_commands_use_the_same_lock_object(store):
    """The regression test for disjoint keyspaces: whatever lock a canvas
    command would take for "demo", a DeleteProject on "demo" must take too."""
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(DeleteProject(project="demo"), USER)
    assert "demo" in store._locks
    assert set(store._locks) == {"demo"}


async def test_apply_reports_the_author_to_the_change_listener(store):
    seen = []

    async def listener(project_id, event):
        seen.append((project_id, event))

    store.on_change = listener
    await store.apply(CreateProject(name="watched"), USER)
    assert seen[0][0] == "watched"
    assert seen[0][1]["author"] == {"kind": "user", "id": "local"}
