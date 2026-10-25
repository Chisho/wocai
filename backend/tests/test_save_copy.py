"""Pass 8 (design §D8, C24–C26 as Q1 changed them, C29, case 13): Save a
copy keeps one file as it is on disk as a dated copy in files/. The stamp
in the name is the browser's local time, sent in the request; the server
checks only its form. One copy is one entry of the user that Undo removes.
"""

from __future__ import annotations

import asyncio
import errno
import hashlib
import io
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

import wocai.store.commands.files as file_commands
import wocai.store.store as store_module
from tests.fake_llm import ScriptedModel, finish, tool
from tests.phase_harness import make_world, settle, with_run_folder
from tests.run_fixtures import make_run
from wocai.main import create_app
from wocai.store import confined
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    DeleteRun,
    SaveCopy,
    UpdateAgentSettings,
    WriteFile,
)
from wocai.store.commands.files import check_stamp, copy_name
from wocai.store.paths import PathError, assert_copy_source
from wocai.store.store import ProjectStore
from wocai.store.watcher import ProjectWatcher

USER = Author()
STAMP = "2026-10-25-1432"
SOURCE = "agents/a/runs/r/report.md"
COPY = f"files/report-{STAMP}.md"
posix_only = pytest.mark.skipif(os.name != "posix", reason="links and FIFOs; the container run covers this")


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="a", position=Position(x=0, y=0)), USER)
    await make_run(made, "r", {"report.md": "the report\n"}, agent="a")
    return made


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def save(path: str = SOURCE, stamp: str = STAMP) -> SaveCopy:
    return SaveCopy(project="demo", path=path, stamp=stamp)


# -- the name ----------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "n", "expected"),
    [
        ("report.md", 1, "report-2026-10-25-1432.md"),
        ("report.md", 2, "report-2026-10-25-1432-2.md"),
        ("report.md", 3, "report-2026-10-25-1432-3.md"),
        ("archive.tar.gz", 1, "archive.tar-2026-10-25-1432.gz"),
        ("Makefile", 1, "Makefile-2026-10-25-1432"),
    ],
)
def test_copy_name(name, n, expected):
    assert copy_name(name, STAMP, n) == expected


# -- the sources -------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "files/a.md",
        "agents/a/runs/r/run.json",
        "agents/a/runs/r/stdout.txt",
        "environment/requirements.in",
        "agents/a/soul.md",
    ],
)
def test_allowed_copy_sources(path):
    assert_copy_source(path)


@pytest.mark.parametrize(
    "path",
    [
        "canvas.json",
        "history/log.jsonl",
        "assistant/memory.md",
        "assistant/transcript.jsonl",
        "notes.md",
        "Files/a.md",
        "../x",
        "files",
        "files/a:b.md",
    ],
)
def test_refused_copy_sources(path):
    with pytest.raises(PathError) as exc:
        assert_copy_source(path)
    assert exc.value.code == "copy_source"
    assert exc.value.message.endswith(
        "cannot be copied. Save a copy of a file under files/, agents/ or environment/."
    )


async def test_a_temp_name_is_refused_as_a_copy_source(store):
    root = store.project_root("demo")
    temp = "files/.wocai-0123456789abcdef.tmp"
    (root / temp).write_bytes(b"half")
    with pytest.raises(PathError) as exc:
        await store.apply(save(temp), USER)
    assert exc.value.code == "copy_source"
    assert names(root / "files") == [".wocai-0123456789abcdef.tmp"]


# -- the stamp ---------------------------------------------------------


@pytest.mark.parametrize("stamp", ["2026-10-25-1432", "2026-02-28-0000"])
def test_the_stamp_form_is_checked_only(stamp):
    assert check_stamp(stamp) == stamp
    assert save(stamp=stamp).stamp == stamp


@pytest.mark.parametrize(
    "stamp",
    ["2026-13-01-1200", "2026-10-25 14:32", "20261025-1432", "", "2026-02-30-1200", "2026-10-25-2400",
     "2026-10-25-1432\n", "٢٠٢٦-10-25-1432"],
)
def test_a_stamp_of_another_form_is_refused(stamp):
    with pytest.raises(ValueError, match="stamp must be the local date and time as YYYY-MM-DD-HHMM"):
        check_stamp(stamp)
    with pytest.raises(ValueError, match="stamp must be the local date and time as YYYY-MM-DD-HHMM"):
        save(stamp=stamp)


# -- the copy ----------------------------------------------------------


async def test_the_copy_holds_the_same_bytes_also_for_a_binary_file(store):
    root = store.project_root("demo")
    data = bytes(range(256)) * 40 + b"\x00\xff\r\n"
    (root / "files" / "picture.png").write_bytes(data)
    result = await store.apply(save("files/picture.png"), USER)
    assert result.changed_paths == [f"files/picture-{STAMP}.png"]
    assert result.canvas_changed
    assert (root / "files" / f"picture-{STAMP}.png").read_bytes() == data
    assert (root / "files" / "picture.png").read_bytes() == data
    text = await store.apply(save(), USER)
    assert text.changed_paths == [COPY]
    assert (root / COPY).read_bytes() == b"the report\n"


async def test_a_second_copy_with_the_same_stamp_gets_minus_2_and_a_name_in_another_case_counts(store):
    root = store.project_root("demo")
    first = await store.apply(save(), USER)
    second = await store.apply(save(), USER)
    assert (first.changed_paths, second.changed_paths) == ([COPY], [f"files/report-{STAMP}-2.md"])
    (root / "files" / f"REPORT-{STAMP}-3.MD").write_bytes(b"mine")
    third = await store.apply(save(), USER)
    assert third.changed_paths == [f"files/report-{STAMP}-4.md"]
    assert (root / "files" / f"REPORT-{STAMP}-3.MD").read_bytes() == b"mine"
    other = await store.apply(save(stamp="2026-10-25-1433"), USER)
    assert other.changed_paths == ["files/report-2026-10-25-1433.md"]


@posix_only
async def test_a_link_at_the_name_counts_as_taken(store, tmp_path):
    root = store.project_root("demo")
    outside = tmp_path / "outside.md"
    outside.write_text("outside", encoding="utf-8")
    os.symlink(outside, root / COPY)
    result = await store.apply(save(), USER)
    assert result.changed_paths == [f"files/report-{STAMP}-2.md"]
    assert outside.read_text(encoding="utf-8") == "outside"


@posix_only
async def test_a_link_at_the_source_or_at_a_folder_and_a_fifo_are_refused(store, tmp_path):
    root = store.project_root("demo")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    os.symlink(outside, root / "files" / "link.txt")
    os.symlink(root / "agents" / "a" / "runs", root / "files" / "through")
    os.symlink(root / "files" / "real.txt", root / "files" / "inner.txt")
    (root / "files" / "real.txt").write_text("real", encoding="utf-8")
    os.mkfifo(root / "files" / "pipe")
    before = (names(root / "files"), len(store.history("demo").entries))
    for path in ("files/link.txt", "files/through/r/report.md", "files/inner.txt"):
        with pytest.raises(PathError) as exc:
            await store.apply(save(path), USER)
        assert exc.value.code == "path_outside_project", path
    for path in ("files/pipe", "files/through-not-there.md"):
        with pytest.raises(PathError) as exc:
            await store.apply(save(path), USER)
        assert exc.value.code == "not_found", path
    (root / "files" / "sub").mkdir()
    with pytest.raises(PathError) as exc:
        await store.apply(save("files/sub"), USER)
    assert exc.value.code == "not_found"
    assert (names(root / "files"), len(store.history("demo").entries)) == (
        sorted([*before[0], "sub"]), before[1]
    )


async def test_over_100_mib_and_a_missing_files_folder_are_refused(store, monkeypatch):
    root = store.project_root("demo")
    assert file_commands.IMPORT_FILE_MAX_BYTES == 100 * 1024 * 1024
    (root / "files" / "big.bin").write_bytes(b"12345")
    before = len(store.history("demo").entries)
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 4)
    with pytest.raises(PathError) as exc:
        await store.apply(save("files/big.bin"), USER)
    assert exc.value.code == "file_too_large"
    assert exc.value.message == "files/big.bin is 5 B. A copy can be at most 100 MiB. Copy it in VS Code."
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 5)
    await store.apply(save("files/big.bin"), USER)
    assert len(store.history("demo").entries) == before + 1
    monkeypatch.undo()
    for child in (root / "files").iterdir():
        child.unlink()
    (root / "files").rmdir()
    with pytest.raises(PathError) as exc:
        await store.apply(save(), USER)
    assert (exc.value.code, exc.value.message) == ("not_found", "The folder files/ is missing.")
    assert not (root / "files").exists(), "the copy reports a missing folder and does not repair it"


async def test_a_255_character_name_with_a_long_suffix_fails_closed_before_any_write(store):
    """The stamp and the suffix stay whole, so a suffix that leaves no room
    makes a name over the limit: the name check refuses it, and nothing is
    written, not even a temp file."""
    root = store.project_root("demo")
    name = "a." + "x" * 253
    assert len(name) == 255
    (root / "files" / name).write_bytes(b"x")
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(save(f"files/{name}"), USER)
    assert exc.value.code == "invalid_name"
    assert names(root / "files") == [name]
    assert len(store.history("demo").entries) == before


# -- the history -------------------------------------------------------


async def test_the_entry_is_the_users_and_undo_and_redo_work(store):
    root = store.project_root("demo")
    await store.apply(save(), USER)
    entry = store.history("demo").entries[-1]
    assert entry.command == "SaveCopy" and entry.reversible
    assert entry.author.id == "local" and entry.summary == (
        "saved a copy of agents/a/runs/r/report.md as files/report-2026-10-25-1432.md"
    )
    assert entry.paths == [COPY]
    assert [(op.op, op.path, op.before, op.captured) for op in entry.files] == [
        ("write", COPY, None, True)
    ]
    await store.undo("demo", USER)
    assert names(root / "files") == []
    await store.redo("demo", USER)
    assert (root / COPY).read_bytes() == b"the report\n"


async def test_deleting_the_source_run_leaves_the_copy(store):
    root = store.project_root("demo")
    await store.apply(save(), USER)
    await store.apply(DeleteRun(project="demo", agent="a", run_id="r"), USER)
    assert not (root / "agents" / "a" / "runs" / "r").exists()
    assert (root / COPY).read_bytes() == b"the report\n"
    await store.undo("demo", USER)  # the delete of a run is not undoable: Undo takes the copy
    assert names(root / "files") == []


async def test_the_copy_is_not_on_canvas(store):
    canvas = store.project_root("demo") / "canvas.json"
    before = canvas.read_bytes()
    await store.apply(save(), USER)
    assert canvas.read_bytes() == before
    view = store.get_project("demo")
    assert view.not_on_canvas == [COPY]
    assert all(node.path != COPY for node in view.canvas.nodes)


@pytest.fixture
async def store_with_watcher(store, tmp_path):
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
    try:
        await seen_by_the_watcher(store, "files/armed.txt")  # the watcher sees events now
        yield store
    finally:
        stop.set()
        await asyncio.wait([task], timeout=5)


async def seen_by_the_watcher(store: ProjectStore, relpath: str, timeout: float = 10.0) -> None:
    """Write `relpath` on disk, past the store, until the watcher records it
    as a disk edit. A positive signal: the watcher handles the events in
    their order, so it has also handled each event that came before."""
    path = store.project_root("demo") / relpath
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    writes = 0
    next_write = loop.time()

    def recorded() -> bool:
        return any(
            entry.author.kind == "disk_edit" and relpath in entry.paths
            for entry in store.history("demo").entries
        )

    while not recorded():
        assert loop.time() < deadline, f"the watcher did not record {relpath}"
        # Again every 0.5 s: an event before the watcher is ready is lost.
        if loop.time() >= next_write:
            writes += 1
            path.write_bytes(f"write {writes}\n".encode())
            next_write = loop.time() + 0.5
        await asyncio.sleep(0.05)


async def test_the_watcher_records_no_second_entry(store_with_watcher):
    store = store_with_watcher
    before = len(store.history("demo").entries)
    await store.apply(save(), USER)
    await seen_by_the_watcher(store, "files/after.txt")  # so it handled the copy's events
    entries = store.history("demo").entries[before:]
    assert entries[0].command == "SaveCopy"
    later = entries[1:]
    assert later and all(entry.paths == ["files/after.txt"] for entry in later)
    assert not any(COPY in entry.paths for entry in later)


# -- the route ---------------------------------------------------------


@pytest.fixture
async def app_client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/projects", json={"name": "demo"})
        await app.state.environments.wait_idle("demo")
        await client.post("/api/projects/demo/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
        await make_run(app.state.store, "r", {"report.md": "the report\n"}, agent="a")
        yield client, tmp_path / "projects" / "demo"


async def test_the_route_returns_the_path_and_the_codes(app_client, monkeypatch):
    client, root = app_client
    ok = await client.post("/api/projects/demo/copy", json={"path": SOURCE, "stamp": STAMP})
    assert ok.status_code == 200, ok.text
    assert ok.json()["path"] == COPY
    assert COPY in ok.json()["project"]["not_on_canvas"]
    assert (root / COPY).read_bytes() == b"the report\n"

    refused = await client.post("/api/projects/demo/copy", json={"path": "canvas.json", "stamp": STAMP})
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "copy_source"
    assert refused.json()["error"]["message"] == (
        "canvas.json cannot be copied. Save a copy of a file under files/, agents/ or environment/."
    )

    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 4)
    big = await client.post("/api/projects/demo/copy", json={"path": SOURCE, "stamp": STAMP})
    assert big.status_code == 413 and big.json()["error"]["code"] == "file_too_large"
    assert big.json()["error"]["message"] == (
        f"{SOURCE} is 11 B. A copy can be at most 100 MiB. Copy it in VS Code."
    )

    bad = await client.post("/api/projects/demo/copy", json={"path": SOURCE, "stamp": "2026-10-25 14:32"})
    assert bad.status_code == 422
    assert bad.json()["detail"][0]["loc"] == ["body", "stamp"]
    assert bad.json()["detail"][0]["msg"] == "stamp must be the local date and time as YYYY-MM-DD-HHMM"
    none = await client.post("/api/projects/demo/copy", json={"path": SOURCE})
    assert none.status_code == 422
    assert names(root / "files") == [f"report-{STAMP}.md"]


async def test_the_route_uses_the_stamp_of_the_request(app_client, monkeypatch):
    """The server clock says 12:32 UTC; the browser in Bucharest says 14:32
    local. The name has the browser's time."""
    client, root = app_client
    frozen = datetime(2026, 10, 25, 12, 32, tzinfo=timezone.utc)
    monkeypatch.setattr(store_module, "_now", lambda: frozen.strftime("%Y-%m-%dT%H:%M:%SZ"))
    response = await client.post("/api/projects/demo/copy", json={"path": SOURCE, "stamp": STAMP})
    assert response.status_code == 200, response.text
    assert response.json()["path"] == "files/report-2026-10-25-1432.md"
    assert names(root / "files") == ["report-2026-10-25-1432.md"]
    old = await client.post("/api/projects/demo/copy", json={"path": SOURCE, "stamp": "2001-01-01-0000"})
    assert old.json()["path"] == "files/report-2001-01-01-0000.md"


# -- design 13 ---------------------------------------------------------


def write_report(run: str):
    return tool("write_file", path=f"{run}/report.md", text=f"report of {run.rsplit('/', 1)[-1]}\n")


def one_stage_worker() -> ScriptedModel:
    return ScriptedModel(
        [
            with_run_folder(write_report),
            with_run_folder(lambda run: finish([f"{run}/report.md"], "Wrote report.md.")),
        ]
    )


@pytest.fixture
async def run_world(tmp_path: Path, monkeypatch):
    async for http, app, adapters, _ in make_world(tmp_path, monkeypatch, "demo"):
        store = app.state.store
        await store.apply(CreateAgent(project="demo", name="a", position=Position(x=0, y=0)), USER)
        await store.apply(CreateStage(project="demo", agent="a", name="report"), USER)
        await store.apply(
            UpdateAgentSettings(
                project="demo", agent="a", model="fake-agent", budgets={}, outputs=[{"name": "report.md"}]
            ),
            USER,
        )
        yield http, app, adapters
        await app.state.runs.stop(timeout_s=5)
        await settle(app)


async def test_save_a_copy_of_an_output_survives_a_new_run(run_world):
    http, app, adapters = run_world
    store = app.state.store

    def output() -> str | None:
        return next(
            node.resolved_path
            for node in store.get_project("demo").canvas.nodes
            if node.type == "output" and node.label == "report.md"
        )

    adapters["fake-agent"] = one_stage_worker()
    first = await app.state.runs.start("demo", "a", USER)
    await settle(app)
    source = output()
    assert source == f"agents/a/runs/{first.run_id}/report.md"
    response = await http.post("/api/projects/demo/copy", json={"path": source, "stamp": STAMP})
    assert response.status_code == 200, response.text
    copy = response.json()["path"]
    assert copy == COPY

    adapters["fake-agent"] = one_stage_worker()
    second = await app.state.runs.start("demo", "a", USER)
    await settle(app)
    assert output() == f"agents/a/runs/{second.run_id}/report.md"
    assert store.read_file("demo", copy).text == f"report of {first.run_id}\n"
    assert store.get_project("demo").not_on_canvas == [COPY]


# -- fix round 1 (the security review of Task 9) ------------------------


async def test_a_file_made_at_the_name_after_the_listing_is_not_overwritten(store, monkeypatch):
    """Low-1: the copy ends with a step that cannot replace a file. A file
    that a script makes at the chosen name after the listing stays; the
    copy takes the next number, and Undo removes only the copy."""
    root = store.project_root("demo")
    real = confined.listdir

    def listdir(where, relpath):
        found = real(where, relpath)
        if relpath == "files":
            (root / COPY).write_text("made in the race", encoding="utf-8")
        return found

    monkeypatch.setattr(file_commands.confined, "listdir", listdir)
    result = await store.apply(save(), USER)
    monkeypatch.undo()
    assert result.changed_paths == [f"files/report-{STAMP}-2.md"]
    assert (root / COPY).read_text(encoding="utf-8") == "made in the race"
    assert (root / f"files/report-{STAMP}-2.md").read_bytes() == b"the report\n"
    entry = store.history("demo").entries[-1]
    assert entry.summary == f"saved a copy of {SOURCE} as files/report-{STAMP}-2.md"
    assert [(op.path, op.before) for op in entry.files] == [(f"files/report-{STAMP}-2.md", None)]
    await store.undo("demo", USER)
    assert names(root / "files") == [f"report-{STAMP}.md"]
    assert (root / COPY).read_text(encoding="utf-8") == "made in the race"


def _names(*names: str):
    yield from names


@posix_only
def test_the_no_replace_write_takes_the_next_name_and_leaves_no_temp_file(tmp_path):
    root = tmp_path / "p"
    (root / "files").mkdir(parents=True)
    (root / "files" / "a.md").write_bytes(b"first")
    os.symlink(tmp_path / "victim", root / "files" / "b.md")
    with (root / "files" / "a.md").open("rb") as handle:
        name, size, digest = confined.write_stream_new(
            root,
            "files",
            _names("a.md", "b.md", "c.md"),
            handle,
            max_bytes=100,
            too_large=lambda size: PathError("file_too_large", str(size)),
        )
    assert (name, size) == ("c.md", 5)
    assert digest == hashlib.sha256(b"first").hexdigest()
    assert (root / "files" / "a.md").read_bytes() == b"first"
    assert (root / "files" / "c.md").read_bytes() == b"first"
    assert not (tmp_path / "victim").exists()
    assert sorted(os.listdir(root / "files")) == ["a.md", "b.md", "c.md"]


class Growing:
    """A source whose fstat says 1 byte and whose read gives more: a file
    that grows after the stat."""

    def __init__(self, small: Path, data: bytes) -> None:
        self._small = small
        self._data = io.BytesIO(data)

    def fileno(self) -> int:
        return self._small.fileno()

    def read(self, size: int = -1) -> bytes:
        return self._data.read(size)


def test_a_file_that_grows_after_the_stat_is_refused_and_leaves_no_temp_file(tmp_path):
    root = tmp_path / "p"
    (root / "files").mkdir(parents=True)
    (tmp_path / "small").write_bytes(b"1")
    refusal = PathError("file_too_large", "too large")
    with (tmp_path / "small").open("rb") as small:
        with pytest.raises(PathError) as exc:
            confined.write_stream_new(
                root,
                "files",
                _names("a.md"),
                Growing(small, b"123456789"),
                max_bytes=4,
                too_large=lambda size: refusal,
                block=2,
            )
        assert exc.value is refusal
        assert os.listdir(root / "files") == []
        with pytest.raises(PathError) as exc:
            confined.write_stream_new(
                root,
                "files",
                _names("a.md"),
                Growing(small, b""),
                max_bytes=0,
                too_large=lambda size: PathError("file_too_large", f"fstat {size}"),
            )
    assert exc.value.message == "fstat 1", "the fstat refuses before a temp file is made"
    assert os.listdir(root / "files") == []


async def test_a_copy_runs_in_a_thread_and_an_undo_queued_behind_it_is_out_of_date(store, monkeypatch):
    """Low-4: the copy does not stop the event loop. A command of another
    project ends while the copy is held; an Undo that waited at the lock
    was picked before the copy, so it is refused (R8)."""
    assert SaveCopy.in_thread
    await store.apply(CreateProject(name="other"), USER)
    await store.apply(WriteFile(project="demo", path="files/g.md", text="g"), USER)
    original = confined.write_stream_new
    entered, release = threading.Event(), threading.Event()

    def held(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=10)
        return original(*args, **kwargs)

    monkeypatch.setattr(confined, "write_stream_new", held)
    copying = asyncio.create_task(store.apply(save(), USER))
    while not entered.is_set():
        await asyncio.sleep(0.01)
    await asyncio.wait_for(
        store.apply(WriteFile(project="other", path="files/o.md", text="o"), USER), 5
    )
    undo = asyncio.ensure_future(store.undo("demo", USER))
    await asyncio.sleep(0.05)
    assert not undo.done() and not copying.done()
    release.set()
    await copying
    with pytest.raises(PathError) as exc:
        await undo
    assert exc.value.code == "history_out_of_date"
    assert names(store.project_root("demo") / "files") == ["g.md", f"report-{STAMP}.md"]


@posix_only
async def test_a_link_loop_at_the_source_is_400_over_http(app_client):
    client, root = app_client
    os.symlink("loop", root / "files" / "loop")
    response = await client.post("/api/projects/demo/copy", json={"path": "files/loop", "stamp": STAMP})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "path_outside_project"
    assert "link loop" in response.json()["error"]["message"]


async def test_a_long_path_is_refused_over_http(app_client):
    client, _ = app_client
    copy = await client.post("/api/projects/demo/copy", json={"path": "f" * 4097, "stamp": STAMP})
    assert copy.status_code == 422
    assert copy.json()["detail"][0]["loc"] == ["body", "path"]
    long = "files/" + "/".join(["d" * 250] * 20) + "/x.md"
    read = await client.get("/api/projects/demo/file", params={"path": long})
    assert read.status_code == 400 and read.json()["error"]["code"] == "invalid_name"


async def test_the_mirror_reads_the_copy_in_the_thread_of_the_copy(store, monkeypatch):
    """Low-4: the mirror reads and hashes the new file; for 100 MiB that
    must not stop the event loop either. A plain write keeps the mirror on
    the loop."""
    from wocai.store.mirror import Mirror

    original = Mirror.update_from_ops
    threads: list[bool] = []

    def spy(self, ops):
        threads.append(threading.current_thread() is threading.main_thread())
        return original(self, ops)

    monkeypatch.setattr(Mirror, "update_from_ops", spy)
    await store.apply(save(), USER)
    await store.apply(WriteFile(project="demo", path="files/w.md", text="w"), USER)
    assert threads == [False, True]
    mirror = store.mirror("demo")
    assert mirror.state[COPY].sha == hashlib.sha256(b"the report\n").hexdigest()


# -- fix round 2 (the re-review of fix round 1) --------------------------


def _temp_names(folder: Path) -> list[str]:
    return [name for name in os.listdir(folder) if name.startswith(".wocai-")]


@posix_only
@pytest.mark.parametrize("swap", ["a symlink", "a hard link"])
async def test_a_temp_file_swapped_before_the_link_is_refused_and_removed(store, tmp_path, monkeypatch, swap):
    """Low-A: the link is made from the NAME of the temp file. A script
    that puts a link, or another file, at that name after the write must
    not make the copy: the inode is checked after the link."""
    root = store.project_root("demo")
    secret = tmp_path / "secret.txt"
    secret.write_text("sk-secret", encoding="utf-8")
    (root / "files" / "other.md").write_text("other", encoding="utf-8")
    real_link = os.link

    def link(src, dst, *args, **kwargs):
        fd = kwargs["src_dir_fd"]
        os.unlink(src, dir_fd=fd)
        if swap == "a symlink":
            os.symlink(str(secret), src, dir_fd=fd)
        else:
            real_link("other.md", src, src_dir_fd=fd, dst_dir_fd=fd)
        return real_link(src, dst, *args, **kwargs)

    monkeypatch.setattr(confined.os, "link", link)
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(save(), USER)
    monkeypatch.undo()
    assert exc.value.code == "write_conflict"
    assert exc.value.message == (
        f"{COPY}: the temp file of the copy changed on disk during the copy, "
        "so the copy was removed. Try again."
    )
    assert names(root / "files") == ["other.md"]
    assert (root / "files" / "other.md").read_text(encoding="utf-8") == "other"
    assert len(store.history("demo").entries) == before


@pytest.mark.parametrize("code", [errno.EPERM, errno.EXDEV, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK])
async def test_a_file_system_that_cannot_make_a_link_gives_a_clear_refusal(store, monkeypatch, code):
    """Low-C: the copy needs a hard link in files/. When the file system
    cannot make one, the refusal says so, and no temp file stays."""
    root = store.project_root("demo")

    def link(*args, **kwargs):
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(confined.os, "link", link)
    before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(save(), USER)
    monkeypatch.undo()
    assert exc.value.code == "copy_not_supported"
    assert exc.value.message == (
        f"The file system of files/ cannot make the copy ({os.strerror(code)}). "
        "Copy the file in VS Code."
    )
    assert names(root / "files") == []
    assert len(store.history("demo").entries) == before


async def test_a_file_system_that_cannot_make_a_link_is_507_over_http(app_client, monkeypatch):
    client, root = app_client
    from wocai.main import _STATUS_FOR_CODE

    assert _STATUS_FOR_CODE["copy_not_supported"] == 507

    def link(*args, **kwargs):
        raise OSError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(confined.os, "link", link)
    response = await client.post("/api/projects/demo/copy", json={"path": SOURCE, "stamp": STAMP})
    monkeypatch.undo()
    assert response.status_code == 507
    assert response.json()["error"]["code"] == "copy_not_supported"
    assert _temp_names(root / "files") == [] and names(root / "files") == []


class Counted(Growing):
    """A source that records the size of each read."""

    def __init__(self, small, data: bytes) -> None:
        super().__init__(small, data)
        self.asked: list[int] = []

    def read(self, size: int = -1) -> bytes:
        self.asked.append(size)
        return super().read(size)


def test_the_read_stops_at_the_limit_plus_one_byte(tmp_path):
    """Info-2: SPEC §11 caps the read at the limit plus one byte, also with
    a block larger than what is left."""
    root = tmp_path / "p"
    (root / "files").mkdir(parents=True)
    (tmp_path / "small").write_bytes(b"1")
    with (tmp_path / "small").open("rb") as small:
        source = Counted(small, b"x" * 100)
        with pytest.raises(PathError):
            confined.write_stream_new(
                root,
                "files",
                _names("a.md"),
                source,
                max_bytes=10,
                too_large=lambda size: PathError("file_too_large", str(size)),
                block=8,
            )
    assert source.asked == [8, 3]
    assert os.listdir(root / "files") == []


async def test_the_startup_scan_reads_the_mirror_under_the_project_lock(store, tmp_path, monkeypatch):
    """Low-B: a Save a copy changes the mirror in its worker thread, so the
    startup scan reads the mirror only under the project lock."""
    from wocai.store.mirror import Mirror

    root = store.project_root("demo")
    (root / "files" / "offline.md").write_text("edited while the app was off", encoding="utf-8")
    original = Mirror.scan
    locked: list[bool] = []

    def spy(self):
        locked.append(store._locks["demo"].locked())
        return original(self)

    monkeypatch.setattr(Mirror, "scan", spy)
    watcher = ProjectWatcher(
        store=store,
        projects_root=tmp_path / "projects",
        live_run_for=lambda project, agent: None,
        live_runs=lambda project: set(),
        force_polling=False,
        poll_ms=200,
    )
    await watcher.reconcile_all()
    assert locked == [True]
    entry = store.history("demo").entries[-1]
    assert entry.author == Author(kind="disk_edit", id="startup") and entry.paths == ["files/offline.md"]
    assert not store._locks["demo"].locked()


async def test_the_startup_scan_waits_for_a_copy_in_its_thread(store, tmp_path, monkeypatch):
    """Low-B: the scan of a project waits at the lock while a copy writes
    the mirror in its thread."""
    original = confined.write_stream_new
    entered, release = threading.Event(), threading.Event()

    def held(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=10)
        return original(*args, **kwargs)

    monkeypatch.setattr(confined, "write_stream_new", held)
    copying = asyncio.create_task(store.apply(save(), USER))
    while not entered.is_set():
        await asyncio.sleep(0.01)
    watcher = ProjectWatcher(
        store=store,
        projects_root=tmp_path / "projects",
        live_run_for=lambda project, agent: None,
        live_runs=lambda project: set(),
        force_polling=False,
        poll_ms=200,
    )
    scan = asyncio.ensure_future(watcher.reconcile_all())
    await asyncio.sleep(0.05)
    assert not scan.done()
    release.set()
    await copying
    await scan
    assert not any(e.author.kind == "disk_edit" for e in store.history("demo").entries)
