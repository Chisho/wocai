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


# -- names on disk that the app cannot use ------------------------------------
#
# A Linux name that is not UTF-8 reaches Python with each bad byte as one lone
# surrogate (surrogateescape). Such a name cannot go into a JSON answer and
# cannot exist on Windows, so the name check refuses it, the same as "a:b".
# A scan leaves out every name the check refuses: it is not listed, not
# indexed, not "Not on canvas", and the folder around it still works — the
# rule the watcher already keeps for history (`_under_disk_path`).

NOT_UTF8 = (b"\xe9" * 100).decode("utf-8", "surrogateescape")  # 100 bytes on disk


def test_a_name_that_is_not_utf8_or_holds_a_lone_surrogate_is_refused_cleanly():
    from wocai.store.paths import validate_segment

    for name in (NOT_UTF8, "\ud800", "a\udcffb"):
        with pytest.raises(PathError) as exc:
            validate_segment(name)
        assert exc.value.code == "invalid_name"
        assert "UTF-8" in exc.value.message
        exc.value.message.encode("utf-8")  # the message itself can be sent


posix_only = pytest.mark.skipif(os.name != "posix", reason="names Windows cannot hold")


@posix_only
async def test_a_scan_leaves_out_names_the_app_cannot_use_and_keeps_the_rest(store):
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="files/a.txt", text="A"), USER)
    await store.apply(WriteFile(project="demo", path="files/sub/b.txt", text="B"), USER)
    files = os.fsencode(root / "files")
    for odd in (b"\xe9" * 100, b"a:b"):
        with open(files + b"/" + odd, "wb") as handle:
            handle.write(b"odd")
        os.mkdir(files + b"/sub/" + odd + b"-dir")
        with open(files + b"/sub/" + odd + b"-dir/c.txt", "wb") as handle:
            handle.write(b"c")
    listing = store.list_folder("demo", "files")
    assert [entry.name for entry in listing.entries] == ["a.txt", "sub"]
    assert listing.entries[1].items == 1
    assert listing.truncated is False
    assert listing.hidden == 2
    sub = store.list_folder("demo", "files/sub")
    assert [entry.name for entry in sub.entries] == ["b.txt"]
    assert sub.hidden == 2
    assert store.file_index("demo", "files").paths == ["files/a.txt", "files/sub/b.txt"]
    assert store.get_project("demo").not_on_canvas == ["files/a.txt", "files/sub/b.txt"]
    assert store.get_project("demo").not_on_canvas_hidden == 4
    # An agent folder, a run folder and a run's file with such a name.
    agents = os.fsencode(root / "agents")
    os.makedirs(agents + b"/x/runs/20260101-000000")
    for odd in (b"\xe9" * 100, b"a:b"):
        os.mkdir(agents + b"/" + odd)
        os.mkdir(agents + b"/x/runs/" + odd)
        with open(agents + b"/x/runs/20260101-000000/" + odd, "wb") as handle:
            handle.write(b"odd")
    view = store.get_project("demo")
    view.model_dump_json()  # the whole view can be sent
    assert all("a:b" not in path for path in view.not_declared)
    assert view.not_declared_hidden == 2
    assert store.list_runs("demo") == []


def put_odd(folder: Path) -> None:
    """One file named in bytes that are not UTF-8, and one folder "a:b"."""
    raw = os.fsencode(folder)
    os.makedirs(raw, exist_ok=True)
    with open(raw + b"/" + b"\xe9" * 100, "wb") as handle:
        handle.write(b"odd")
    os.mkdir(raw + b"/a:b")
    with open(raw + b"/a:b/c.txt", "wb") as handle:
        handle.write(b"c")


@posix_only
async def test_list_dir_and_walk_dir_skip_names_the_app_cannot_use(store):
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="agents/x/workspace/a.txt", text="A"), USER)
    await store.apply(WriteFile(project="demo", path="agents/x/workspace/d/b.txt", text="B"), USER)
    put_odd(root / "agents" / "x" / "workspace")
    listed = store.list_dir("demo", "agents/x/workspace")
    assert listed.paths == ["agents/x/workspace/a.txt", "agents/x/workspace/d/"]
    assert listed.skipped == 2
    walked = store.walk_dir("demo", "agents/x/workspace", max_entries=50)
    assert sorted(walked.paths) == [
        "agents/x/workspace/a.txt", "agents/x/workspace/d/", "agents/x/workspace/d/b.txt"
    ]
    assert (walked.truncated, walked.skipped) == (False, 2)


@posix_only
async def test_the_environment_logs_skip_a_name_the_app_cannot_use(store):
    root = store.project_root("demo")
    logs = root / "environment" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "20260101-000000-sync.log").write_text("sync ok\n", encoding="utf-8")
    # "$" in the log name pattern also matches before a final newline.
    (logs / "20260101-000001-sync.log\n").write_text("sync ok\n", encoding="utf-8")
    put_odd(logs)
    view = store.read_environment("demo")
    assert [log.name for log in view.logs] == ["20260101-000000-sync.log"]
    view.model_dump_json()


@posix_only
async def test_the_files_a_script_made_skip_a_name_the_app_cannot_use(store):
    from wocai.store.commands import CreateRunFolder

    await store.apply(
        CreateRunFolder(project="demo", agent="x", run_id="20260101-000000"),
        Author(kind="agent_run", id="r1"),
    )
    folder = store.project_root("demo") / "agents" / "x" / "runs" / "20260101-000000"
    (folder / "out.csv").write_text("a\n", encoding="utf-8")
    put_odd(folder)
    with open(os.fsencode(folder) + b"/b:c.txt", "wb") as handle:
        handle.write(b"odd")
    made = store.list_script_made("demo", "x", "20260101-000000", max_entries=1)
    # Only regular files count: the "a:b" folder is not a made file.
    assert (made.names, made.truncated, made.hidden) == (["out.csv"], False, 2)


# -- a folder command on a folder that holds an unusable name (SPEC §12) -----------
#
# Refused before it changes anything, and the refusal names the file: no op,
# no partial history entry, every file where it was.

ODD_NAMES = [b"a:b.txt", b"\xe9" * 100]


def shown(raw: bytes) -> str:
    """How a refusal names a file whose name is in raw bytes."""
    return raw.decode("utf-8", "backslashreplace")


def disk(root: Path) -> list[bytes]:
    found = []
    for folder, dirs, files in os.walk(os.fsencode(root)):
        found += [os.path.join(folder, name) for name in dirs + files]
    return sorted(found)


@posix_only
@pytest.mark.parametrize("odd", ODD_NAMES, ids=["colon", "not-utf8"])
@pytest.mark.parametrize("command", ["DeleteRun", "DeleteAgent", "RenameAgent", "RenameStage"])
async def test_a_folder_command_on_a_folder_with_an_unusable_name_is_refused_before_it_changes_anything(
    store, odd, command
):
    from wocai.store.commands import CreateRunFolder, CreateStage, DeleteAgent, DeleteRun, RenameAgent, RenameStage

    root = store.project_root("demo")
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    await store.apply(
        CreateRunFolder(project="demo", agent="x", run_id="20260101-000000"),
        Author(kind="agent_run", id="r1"),
    )
    stage = store.stage_folders("demo", "x")[0]
    where = {
        "DeleteRun": "agents/x/runs/20260101-000000",
        "DeleteAgent": "agents/x/workspace",
        "RenameAgent": "agents/x/workspace",
        "RenameStage": f"agents/x/workflow/{stage}",
    }[command]
    with open(os.fsencode(root / where) + b"/" + odd, "wb") as handle:
        handle.write(b"odd")
    cmd = {
        "DeleteRun": DeleteRun(project="demo", agent="x", run_id="20260101-000000"),
        "DeleteAgent": DeleteAgent(project="demo", agent="x"),
        "RenameAgent": RenameAgent(project="demo", agent="x", name="y"),
        "RenameStage": RenameStage(project="demo", agent="x", folder=stage, name="renamed"),
    }[command]
    before_disk = disk(root)
    before_log = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(cmd, USER)
    assert exc.value.code == "invalid_name"
    assert f"{where}/{shown(odd)}" in exc.value.message
    assert "VS Code" in exc.value.message
    exc.value.message.encode("utf-8")
    assert disk(root) == before_disk
    assert len(store.history("demo").entries) == before_log


@posix_only
async def test_the_startup_scan_records_the_other_edits_when_a_name_is_unusable(store, tmp_path):
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="files/a.txt", text="A"), USER)
    (root / "files" / "a.txt").write_text("edited by hand", encoding="utf-8")
    put_odd(root / "files")
    watcher = ProjectWatcher(
        store=store,
        projects_root=tmp_path / "projects",
        live_run_for=lambda project, agent: None,
        live_runs=lambda project: set(),
        force_polling=False,
        poll_ms=200,
    )
    await watcher.reconcile_all()
    last = store.history("demo").entries[-1]
    assert last.author.kind == "disk_edit"
    assert last.paths == ["files/a.txt"]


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


# -- C1: a stage reorder checks every stage before the first move ---------------------


def canvas_bytes(store) -> bytes:
    return (store.project_root("demo") / "canvas.json").read_bytes()


async def three_stages(store) -> None:
    from wocai.store.commands import CreateStage

    for name in ("a", "b", "c"):
        await store.apply(CreateStage(project="demo", agent="x", name=name), USER)
    assert store.stage_folders("demo", "x") == ["10-a", "20-b", "30-c"]


def put_in(store, relpath: str, odd: bytes) -> None:
    with open(os.fsencode(store.project_root("demo") / relpath) + b"/" + odd, "wb") as handle:
        handle.write(b"odd")


@posix_only
@pytest.mark.parametrize("odd", ODD_NAMES, ids=["colon", "not-utf8"])
async def test_a_reorder_with_an_unusable_name_in_the_stage_that_moves_second_is_refused(store, odd):
    from wocai.store.commands import ReorderStages

    await three_stages(store)
    put_in(store, "agents/x/workflow/10-a", odd)  # the order moves 30-c first, 10-a second
    root = store.project_root("demo")
    before = (disk(root), len(store.history("demo").entries), canvas_bytes(store))
    with pytest.raises(PathError) as exc:
        await store.apply(ReorderStages(project="demo", agent="x", order=["30-c", "10-a", "20-b"]), USER)
    assert exc.value.code == "invalid_name"
    assert f"agents/x/workflow/10-a/{shown(odd)}" in exc.value.message
    assert (disk(root), len(store.history("demo").entries), canvas_bytes(store)) == before


@posix_only
async def test_a_new_stage_that_needs_a_renumber_is_refused_when_a_stage_holds_an_unusable_name(store):
    from wocai.store.commands import CreateStage

    await store.apply(CreateStage(project="demo", agent="x", name="a"), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="b"), USER)
    for name in ("c", "d", "e"):
        await store.apply(CreateStage(project="demo", agent="x", name=name, after=10), USER)
    assert store.stage_folders("demo", "x") == ["10-a", "11-e", "12-d", "15-c", "20-b"]
    put_in(store, "agents/x/workflow/20-b", b"a:b.txt")
    root = store.project_root("demo")
    before = (disk(root), len(store.history("demo").entries), canvas_bytes(store))
    with pytest.raises(PathError) as exc:
        await store.apply(CreateStage(project="demo", agent="x", name="f", after=10), USER)
    assert exc.value.code == "invalid_name"
    assert "agents/x/workflow/20-b/a:b.txt" in exc.value.message
    assert (disk(root), len(store.history("demo").entries), canvas_bytes(store)) == before


# -- I1: an undo or a redo checks every folder it moves before the first move ---------


@posix_only
@pytest.mark.parametrize("folder", ["10-c", "20-a", "30-b"])
async def test_the_undo_of_a_reorder_is_refused_when_a_moved_stage_holds_an_unusable_name(store, folder):
    from wocai.store.commands import ReorderStages

    await three_stages(store)
    await store.apply(ReorderStages(project="demo", agent="x", order=["30-c", "10-a", "20-b"]), USER)
    put_in(store, f"agents/x/workflow/{folder}", b"a:b.txt")
    root = store.project_root("demo")
    before = (disk(root), len(store.history("demo").entries), canvas_bytes(store))
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "invalid_name"
    assert "a:b.txt" in exc.value.message and "VS Code" in exc.value.message
    assert (disk(root), len(store.history("demo").entries), canvas_bytes(store)) == before


@posix_only
@pytest.mark.parametrize("folder", ["10-a", "20-b", "30-c"])
async def test_the_redo_of_a_reorder_is_refused_when_a_moved_stage_holds_an_unusable_name(store, folder):
    from wocai.store.commands import ReorderStages

    await three_stages(store)
    await store.apply(ReorderStages(project="demo", agent="x", order=["30-c", "10-a", "20-b"]), USER)
    await store.undo("demo", USER)
    assert store.stage_folders("demo", "x") == ["10-a", "20-b", "30-c"]
    put_in(store, f"agents/x/workflow/{folder}", b"a:b.txt")
    root = store.project_root("demo")
    before = (disk(root), len(store.history("demo").entries), canvas_bytes(store))
    with pytest.raises(PathError) as exc:
        await store.redo("demo", USER)
    assert exc.value.code == "invalid_name"
    assert "a:b.txt" in exc.value.message and "VS Code" in exc.value.message
    assert (disk(root), len(store.history("demo").entries), canvas_bytes(store)) == before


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
