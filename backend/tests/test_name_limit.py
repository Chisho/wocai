"""CR-015: one name limit. A write makes its temp file with a name of one fixed
length, so every file name the app writes may have the 255 characters of a
path segment, and a temp file is never a listing entry, a node or a history
entry."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from wocai.store import confined
from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import CreateAgent, CreateProject, MoveFile, WriteFile
from wocai.store.mirror import is_temp_path, on_surface
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.store.watcher import ProjectWatcher

USER = Author()
TEMP = ".wocai-0123456789abcdef.tmp"


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    return made


def test_a_temp_name_has_one_length_whatever_the_name():
    names = [confined.temp_name_for(name) for name in ("a", "a" * 255, "é" * 255, "a b (2).md")]
    assert {len(name) for name in names} == {len(TEMP)}
    assert all(re.fullmatch(r"\.wocai-[0-9a-f]{16}\.tmp", name) for name in names)
    assert len(set(names)) == len(names)
    assert confined.temp_name_for("a") == confined.temp_name_for("a")


def test_every_place_that_hides_temp_files_knows_the_new_name():
    assert is_temp_path(f"files/{TEMP}")
    assert is_temp_path(f"agents/x/workspace/{TEMP}")
    assert not on_surface(f"files/{TEMP}")
    assert not on_surface(f"agents/x/workspace/{TEMP}")
    assert not on_surface(f"agents/x/workflow/10-a/scripts/{TEMP}")


async def test_a_write_to_a_name_of_255_characters_works_and_leaves_no_temp_file(store):
    root = store.project_root("demo")
    name = "n" * 251 + ".txt"
    assert len(name) == 255
    await store.apply(WriteFile(project="demo", path=f"files/{name}", text="one"), USER)
    await store.apply(WriteFile(project="demo", path=f"files/{name}", text="two"), USER)
    assert (root / "files" / name).read_text(encoding="utf-8") == "two"
    assert [path.name for path in (root / "files").iterdir()] == [name]


async def test_a_name_of_256_characters_is_refused_before_any_write(store):
    root = store.project_root("demo")
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(WriteFile(project="demo", path="files/" + "n" * 256, text="x"), USER)
    assert exc.value.code == "invalid_name"
    assert list((root / "files").iterdir()) == []
    assert len(store.history("demo").entries) == before


async def test_a_move_to_255_characters_works_and_to_256_is_refused(store):
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="files/a.txt", text="A"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(MoveFile(project="demo", path="files/a.txt", to="files/" + "m" * 256), USER)
    assert exc.value.code == "invalid_name"
    assert (root / "files" / "a.txt").read_text(encoding="utf-8") == "A"
    name = "m" * 255
    await store.apply(MoveFile(project="demo", path="files/a.txt", to=f"files/{name}"), USER)
    assert [path.name for path in (root / "files").iterdir()] == [name]


async def test_a_temp_file_is_in_no_listing_and_no_view(store):
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="files/a.txt", text="A"), USER)
    (root / "files" / TEMP).write_bytes(b"half")
    (root / "files" / "sub").mkdir()
    (root / "files" / "sub" / TEMP).write_bytes(b"half")
    assert [entry.name for entry in store.list_folder("demo", "files").entries] == ["a.txt", "sub"]
    assert store.list_folder("demo", "files").entries[1].items == 0
    assert store.file_index("demo", "files").paths == ["files/a.txt"]
    assert store.get_project("demo").not_on_canvas == ["files/a.txt"]


@pytest.fixture
async def watched(store, tmp_path):
    events: list = []
    watcher = ProjectWatcher(
        store=store,
        projects_root=tmp_path / "projects",
        live_run_for=lambda project, agent: None,
        live_runs=lambda project: set(),
        force_polling=False,
        poll_ms=200,
        debounce_ms=100,
    )
    stop = asyncio.Event()
    task = asyncio.create_task(watcher.run(stop))
    await asyncio.sleep(0.3)
    try:
        yield store, events
    finally:
        stop.set()
        await asyncio.wait([task], timeout=5)


async def test_the_watcher_does_not_record_a_temp_file_or_the_apps_own_write(watched, tmp_path):
    store, _ = watched
    root = store.project_root("demo")
    before = len(store.history("demo").entries)
    (root / "files" / TEMP).write_bytes(b"half")
    await store.apply(WriteFile(project="demo", path="files/" + "w" * 255, text="mine"), USER)
    await asyncio.sleep(0.8)
    entries = store.history("demo").entries
    assert len(entries) == before + 1
    assert not any(entry.author.kind == "disk_edit" for entry in entries)
    assert all(TEMP not in path for entry in entries for path in entry.paths)
