"""CR-015: one name limit. A write makes its temp file with a name of one fixed
length, so every file name the app writes may have the 255 characters of a
path segment, and a temp file is never a listing entry, a node or a history
entry."""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

import pytest

from wocai.store import confined
from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import CreateAgent, CreateProject, MoveFile, WriteFile
from wocai.store.commands.files import _numbered, copy_name, fit_name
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
    assert store.list_folder("demo", "files").hidden == 0, "a temp name is hidden by design"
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
        live_turn_for=lambda project: None,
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


# -- the byte limit (SPEC §4, amended 2026-10-17) -----------------------------
#
# The file system counts bytes: a name of 200 "é" is 200 characters and 400
# bytes in UTF-8. It is refused by the name check, before the first write.


def test_the_name_check_counts_bytes_and_names_the_segment():
    from wocai.store.paths import validate_segment

    validate_segment("a" * 255)
    validate_segment("é" * 127 + "a")  # 255 bytes
    with pytest.raises(PathError) as exc:
        validate_segment("é" * 128)  # 128 characters, 256 bytes
    assert exc.value.code == "invalid_name"
    assert "é" * 128 in exc.value.message and "256 bytes" in exc.value.message


async def test_a_write_of_a_name_over_255_bytes_is_refused_before_any_write(store):
    root = store.project_root("demo")
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(WriteFile(project="demo", path="files/" + "é" * 200, text="x"), USER)
    assert exc.value.code == "invalid_name"
    assert "é" * 200 in exc.value.message
    assert list((root / "files").iterdir()) == []
    assert len(store.history("demo").entries) == before


async def test_a_name_of_255_ascii_characters_and_one_of_exactly_255_bytes_are_written(store):
    root = store.project_root("demo")
    wide = "é" * 126 + ".md"  # 129 characters, 255 bytes
    assert len(wide.encode("utf-8")) == 255
    for name in ("a" * 255, wide):
        await store.apply(WriteFile(project="demo", path=f"files/{name}", text=name), USER)
        assert (root / "files" / name).read_text(encoding="utf-8") == name
    assert sorted(path.name for path in (root / "files").iterdir()) == sorted(["a" * 255, wide])


async def test_an_import_of_a_name_over_255_bytes_is_refused_before_any_write(store):
    from wocai.store.commands import ImportedFile, ImportFiles

    root = store.project_root("demo")
    before = len(store.history("demo").entries)
    files = [ImportedFile(path="first.txt", content=b"1"), ImportedFile(path="é" * 200, content=b"2")]
    with pytest.raises(PathError) as exc:
        await store.apply(ImportFiles(project="demo", files=files), USER)
    assert exc.value.code == "invalid_name"
    assert "é" * 200 in exc.value.message
    assert list((root / "files").iterdir()) == []
    assert len(store.history("demo").entries) == before


async def test_a_number_on_a_name_of_255_bytes_keeps_the_byte_limit(store):
    from wocai.store.commands import ImportedFile, ImportFiles

    root = store.project_root("demo")
    name = "é" * 126 + ".md"  # 255 bytes, made by a disk edit
    (root / "files" / name).write_bytes(b"first")
    result = await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path=name, content=b"A")]), USER
    )
    numbered = "é" * 124 + " (2).md"
    assert len(numbered.encode("utf-8")) == 255
    assert (root / "files" / numbered).read_bytes() == b"A"
    assert result.renamed == {f"files/{numbered}": f"files/{name}"}


# -- names the app cannot use -------------------------------------------------
#
# A name that holds a lone surrogate cannot go into a JSON answer, so the name
# check refuses it, the same as "a:b". (The tests of names on disk that only a
# Linux file system can hold are not on this branch: it runs on Windows only.)

NOT_UTF8 = (b"\xe9" * 100).decode("utf-8", "surrogateescape")  # 100 bytes on disk


def test_a_name_that_is_not_utf8_or_holds_a_lone_surrogate_is_refused_cleanly():
    from wocai.store.paths import validate_segment

    for name in (NOT_UTF8, "\ud800", "a\udcffb"):
        with pytest.raises(PathError) as exc:
            validate_segment(name)
        assert exc.value.code == "invalid_name"
        assert "UTF-8" in exc.value.message
        exc.value.message.encode("utf-8")  # the message itself can be sent


def test_a_message_shows_bytes_that_are_not_utf8_and_control_characters_escaped():
    from wocai.store.paths import printable

    assert printable("files/a:b.txt") == "files/a:b.txt"
    assert printable("files/" + (b"\xe9" * 2).decode("utf-8", "surrogateescape")) == "files/\\xe9\\xe9"
    assert printable("files/a\nb\x7f\tc") == "files/a\\x0ab\\x7f\\x09c"
    assert printable("files/\ud800") == "files/\\ud800"


async def test_the_refusal_says_a_name_that_windows_does_not_allow(store):
    from wocai.store.commands import DeleteAgent

    with open(os.fsencode(store.project_root("demo") / "agents" / "x" / "workspace") + b"/CON.txt", "wb") as handle:
        handle.write(b"odd")
    with pytest.raises(PathError) as exc:
        await store.apply(DeleteAgent(project="demo", agent="x"), USER)
    assert "agents/x/workspace/CON.txt" in exc.value.message
    assert "a name that Windows does not allow" in exc.value.message


# -- Pass 8 (C24): one cut for the import's numbers and the copy's stamp ------


STAMP = "2026-10-25-1432"


def test_a_long_stem_is_cut_to_255_characters_and_to_255_bytes_with_multibyte_text():
    tail = f"-{STAMP}.md"
    long = copy_name("n" * 300 + ".md", STAMP, 1)
    assert long == "n" * (255 - len(tail)) + tail and len(long) == 255
    wide = copy_name("é" * 200 + ".md", STAMP, 2)
    tail = f"-{STAMP}-2.md"
    assert wide == "é" * ((255 - len(tail)) // 2) + tail
    assert len(wide.encode("utf-8")) <= 255 and len(wide) <= 255
    assert fit_name("abc", "x" * 300) == "a" + "x" * 300, "one character of the stem stays"


def test_the_import_numbering_still_uses_the_shared_cut():
    stem = "é" * 200
    assert _numbered(stem, ".md", 2) == fit_name(stem, " (2).md")
    assert _numbered(stem, ".md", 2).endswith("é (2).md")
    assert len(_numbered(stem, ".md", 2).encode("utf-8")) <= 255
    assert _numbered("n" * 300, ".txt", 12) == "n" * (255 - len(" (12).txt")) + " (12).txt"
