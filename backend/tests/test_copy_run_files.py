"""Pass 8 Task 5: `CopyRunFiles`, the streaming copy and the thread path (P3, P4).

The copy writes the declared results of a source run into the folder of a
new stage run. It follows no link, reads nothing outside the source run
folder, never writes over a record of the new run, keeps the limits, and
runs in a worker thread under the project lock, so that a large copy does
not stop the event loop and a cancel does not release the lock early."""

from __future__ import annotations

import asyncio
import errno
import hashlib
import io
import os
import threading
import time
from pathlib import Path

import pytest

from wocai.store import confined
from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import (
    CANVAS_HANDLERS,
    CopyRunFiles,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    Revert,
    WriteFile,
    WriteRunState,
)
from wocai.store.commands import runs as run_commands
from wocai.store.paths import PathError
from wocai.store.runstate import RunState, StageState
from wocai.store.store import ProjectStore

P = "demo"
USER = Author()
SOURCE = Author(kind="agent_run", id="S")
TARGET = Author(kind="agent_run", id="T")
S_DIR = "agents/a/runs/S"
T_DIR = "agents/a/runs/T"


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name=P), USER)
    await made.apply(CreateAgent(project=P, name="a", position=Position(x=0, y=0)), USER)
    await made.apply(CreateRunFolder(project=P, agent="a", run_id="S"), SOURCE)
    await made.apply(CreateRunFolder(project=P, agent="a", run_id="T"), TARGET)
    project = made.project_root(P)
    (project / S_DIR / "pages.json").write_bytes(b'{"pages": [1, 2]}\n')
    (project / S_DIR / "sub").mkdir()
    (project / S_DIR / "sub" / "notes.md").write_bytes(b"# Notes\n\xe9 raw bytes\r\n")
    return made


def _copy(*paths: str) -> CopyRunFiles:
    return CopyRunFiles(project=P, agent="a", run_id="T", source_run="S", paths=list(paths))


def _state(run_id: str) -> RunState:
    return RunState(
        run_id=run_id,
        project=P,
        agent="a",
        kind="agent",
        status="running",
        created_at="2026-10-25T10:00:00Z",
        model={"label": "glm", "name": "glm-test"},
        stages=[StageState(folder="10-extract")],
    )


def _target_files(store: ProjectStore) -> list[str]:
    folder = store.project_root(P) / T_DIR
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


async def test_the_copies_have_the_same_relative_paths_and_bytes(store):
    project = store.project_root(P)
    paths = [f"{T_DIR}/pages.json", f"{T_DIR}/sub/notes.md"]
    result = await store.apply(_copy(*paths), TARGET)
    assert result.changed_paths == paths
    assert result.canvas_changed
    for path in paths:
        source = path.replace(T_DIR, S_DIR, 1)
        assert (project / path).read_bytes() == (project / source).read_bytes()
    assert (project / S_DIR / "pages.json").exists()  # a copy, not a move
    assert not (project / T_DIR / "pages.json").is_symlink()
    assert os.stat(project / T_DIR / "pages.json").st_ino != os.stat(project / S_DIR / "pages.json").st_ino


async def test_a_link_at_the_source_or_at_a_folder_of_it_is_refused(store):
    project = store.project_root(P)
    # Both links point inside the source run folder: the copy still refuses them.
    (project / S_DIR / "link.json").symlink_to("pages.json")
    (project / S_DIR / "linkdir").symlink_to("sub", target_is_directory=True)
    for path in (f"{T_DIR}/link.json", f"{T_DIR}/linkdir/notes.md"):
        with pytest.raises(PathError) as exc:
            await store.apply(_copy(f"{T_DIR}/pages.json", path), TARGET)
        assert exc.value.code == "path_outside_project"
        assert "S" in str(exc.value)
    assert _target_files(store) == []  # a refusal writes nothing


async def test_a_fifo_is_refused(store):
    os.mkfifo(store.project_root(P) / S_DIR / "pipe")
    with pytest.raises(PathError) as exc:
        await asyncio.wait_for(store.apply(_copy(f"{T_DIR}/pipe"), TARGET), timeout=10)
    assert exc.value.code == "not_found"
    assert f"{S_DIR}/pipe" in str(exc.value)
    assert _target_files(store) == []


async def test_a_path_outside_the_source_run_folder_is_refused(store):
    project = store.project_root(P)
    (project / "files" / "secret.md").write_text("not a result of run S")
    # A link that leaves the source run folder but stays in the project.
    (project / S_DIR / "escape.md").symlink_to("../../../../files/secret.md")
    for path in (
        f"{S_DIR}/pages.json",  # not in this run's folder
        T_DIR,  # the run folder itself
        "files/secret.md",
        f"{T_DIR}/escape.md",
        f"{T_DIR}/../S/pages.json",
    ):
        with pytest.raises(PathError) as exc:
            await store.apply(_copy(path), TARGET)
        assert exc.value.code in ("out_of_scope", "path_outside_project", "invalid_name"), path
    for agent, run_id, source_run in (("..", "T", "S"), ("a", "T", ".."), ("a", "T", "T")):
        with pytest.raises(PathError):
            await store.apply(
                CopyRunFiles(
                    project=P, agent=agent, run_id=run_id, source_run=source_run,
                    paths=[f"agents/{agent}/runs/{run_id}/pages.json"],
                ),
                TARGET,
            )
    with pytest.raises(PathError) as exc:
        await store.apply(
            CopyRunFiles(project=P, agent="a", run_id="T", source_run="X", paths=[f"{T_DIR}/pages.json"]),
            TARGET,
        )
    assert exc.value.code == "not_found"
    assert _target_files(store) == []


async def test_a_target_that_is_a_run_record_is_refused(store):
    project = store.project_root(P)
    await store.apply(WriteRunState(project=P, agent="a", run_id="T", state=_state("T")), TARGET)
    record = (project / T_DIR / "run.json").read_bytes()
    for name in ("run.json", "RUN.LOG", "Run-Report.md"):
        (project / S_DIR / name).write_text("the record of run S")
        with pytest.raises(PathError) as exc:
            await store.apply(_copy(f"{T_DIR}/pages.json", f"{T_DIR}/{name}"), TARGET)
        assert exc.value.code == "out_of_scope"
        assert name in str(exc.value)
    assert (project / T_DIR / "run.json").read_bytes() == record
    assert _target_files(store) == ["run.json"]
    # The same name in a sub folder is no record of the run: it is copied.
    (project / S_DIR / "sub" / "run.json").write_text("a result")
    await store.apply(_copy(f"{T_DIR}/sub/run.json"), TARGET)
    assert (project / T_DIR / "sub" / "run.json").read_text() == "a result"


async def test_the_file_and_the_total_limits_refuse(store, monkeypatch, tmp_path):
    project = store.project_root(P)
    (project / S_DIR / "ten.bin").write_bytes(b"0123456789")
    (project / S_DIR / "eleven.bin").write_bytes(b"0123456789A")
    monkeypatch.setattr(run_commands, "STAGE_COPY_FILE_MAX_BYTES", 10)
    with pytest.raises(PathError) as exc:
        await store.apply(_copy(f"{T_DIR}/ten.bin", f"{T_DIR}/eleven.bin"), TARGET)
    assert exc.value.code == "copy_too_large"
    assert str(exc.value).endswith(
        f"{S_DIR}/eleven.bin is 11 B, more than 256 MiB, the limit for one copied file. "
        "Run the agent instead."
    )
    monkeypatch.setattr(run_commands, "STAGE_COPY_FILE_MAX_BYTES", 100)
    monkeypatch.setattr(run_commands, "STAGE_COPY_TOTAL_MAX_BYTES", 20)
    with pytest.raises(PathError) as exc:
        await store.apply(_copy(f"{T_DIR}/ten.bin", f"{T_DIR}/eleven.bin"), TARGET)
    assert exc.value.code == "copy_too_large"
    assert str(exc.value).endswith(
        "The results to copy are 21 B, more than 1 GiB. Run the agent instead."
    )
    assert _target_files(store) == []  # a refusal writes nothing
    # The stream keeps its own limit (a file that grows during the copy):
    # it stops, and no temp file stays.
    folder = tmp_path / "stream"
    folder.mkdir()
    with pytest.raises(PathError) as exc:
        confined.write_stream(folder, "out.bin", io.BytesIO(b"x" * 100), max_bytes=99, block=10)
    assert exc.value.code == "copy_too_large"
    assert list(folder.iterdir()) == []


async def test_the_copy_is_logged_not_captured_and_not_undoable(store):
    blobs = store.history(P).blobs.total_bytes()
    await store.apply(_copy(f"{T_DIR}/pages.json", f"{T_DIR}/sub/notes.md"), TARGET)
    entry = store.history(P).entries[-1]
    assert entry.command == "CopyRunFiles"
    assert entry.author.kind == "agent_run" and not entry.reversible
    assert entry.summary == "copied 2 files of run S into run T of a"
    writes = [op for op in entry.files if op.op == "write"]
    assert [op.path for op in writes] == [f"{T_DIR}/pages.json", f"{T_DIR}/sub/notes.md"]
    assert all(op.after is None for op in writes)
    assert all(not op.captured for op in entry.files)
    assert [op.path for op in entry.files if op.op == "dir"] == [f"{T_DIR}/sub"]
    assert store.history(P).blobs.total_bytes() == blobs
    assert store.history(P).cursor().undo.command != "CopyRunFiles"


async def test_the_run_index_still_names_the_run_after_the_copy(store):
    for run_id in ("S", "T"):
        await store.apply(WriteRunState(project=P, agent="a", run_id=run_id, state=_state(run_id)), TARGET)
    assert sorted(r.run_id for r in store.list_runs(P, "a")) == ["S", "T"]
    await store.apply(_copy(f"{T_DIR}/pages.json", f"{T_DIR}/sub/notes.md"), TARGET)
    assert sorted(r.run_id for r in store.list_runs(P, "a")) == ["S", "T"]
    assert store.read_run(P, "a", "T", live={"a/T"}).status == "running"


class _Recording(io.BytesIO):
    def __init__(self, data: bytes) -> None:
        super().__init__(data)
        self.asked: list[int | None] = []

    def read(self, size: int | None = -1) -> bytes:  # type: ignore[override]
        self.asked.append(size)
        return super().read(size)


def test_write_stream_reads_in_blocks_and_never_whole(tmp_path):
    data = os.urandom(3 * 1024 * 1024 + 17)
    source = _Recording(data)
    size, digest = confined.write_stream(tmp_path, "big.bin", source, max_bytes=len(data))
    assert (size, digest) == (len(data), hashlib.sha256(data).hexdigest())
    assert (tmp_path / "big.bin").read_bytes() == data
    assert source.asked and all(n is not None and 0 < n <= 1_048_576 for n in source.asked)
    assert len(source.asked) >= 4
    assert sorted(p.name for p in tmp_path.iterdir()) == ["big.bin"]


class _Slow:
    """A source that sleeps at each read: a copy of a large file."""

    def __init__(self, inner, delay: float) -> None:
        self.inner = inner
        self.delay = delay

    def read(self, size: int = -1) -> bytes:
        time.sleep(self.delay)
        return self.inner.read(size)


async def test_a_large_copy_does_not_block_the_event_loop(store, monkeypatch):
    original = confined.write_stream

    def slow_stream(root, relpath, source, *, max_bytes, block=1_048_576):
        return original(root, relpath, _Slow(source, 0.05), max_bytes=max_bytes, block=4)

    monkeypatch.setattr(confined, "write_stream", slow_stream)
    ticks = 0
    done = False

    async def ticker() -> None:
        nonlocal ticks
        while not done:
            await asyncio.sleep(0.01)
            ticks += 1

    running = asyncio.create_task(ticker())
    try:
        await store.apply(_copy(f"{T_DIR}/pages.json"), TARGET)  # 18 bytes: 6 slow reads
    finally:
        done = True
        await running
    assert ticks >= 3
    assert (store.project_root(P) / T_DIR / "pages.json").exists()


async def test_a_cancel_during_the_copy_waits_for_the_thread_and_logs_the_entry(store, monkeypatch):
    original = confined.write_stream
    entered = threading.Event()
    release = threading.Event()

    def held_stream(root, relpath, source, *, max_bytes, block=1_048_576):
        entered.set()
        assert release.wait(timeout=10)
        return original(root, relpath, source, max_bytes=max_bytes, block=block)

    monkeypatch.setattr(confined, "write_stream", held_stream)
    events: list[dict] = []

    async def on_change(project_id, info):
        events.append(info)

    store.on_change = on_change
    before = len(store.history(P).entries)
    copying = asyncio.create_task(store.apply(_copy(f"{T_DIR}/pages.json"), TARGET))
    while not entered.is_set():
        await asyncio.sleep(0.01)
    lock = store._locks[P]
    # A cancel gets to the task at the next step of the loop, with no I/O
    # and no thread between: the loop does all those steps before the timer
    # of a sleep ends. So "not done" after the sleep is a true result.
    copying.cancel()
    await asyncio.sleep(0.05)
    copying.cancel()  # a second cancel is waited out too
    await asyncio.sleep(0.05)
    assert not copying.done()
    assert lock.locked()  # the lock is held while the thread writes
    other = asyncio.create_task(
        store.apply(CreateRunFolder(project=P, agent="a", run_id="U"), TARGET)
    )
    await _until(lambda: _waiters(lock) == 1)  # another command waits at the lock
    assert not other.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await copying
    assert copying.cancelled()
    entries = store.history(P).entries
    assert entries[before].command == "CopyRunFiles"
    assert entries[before].summary == "copied 1 file of run S into run T of a"
    assert any(e["command"] == "CopyRunFiles" for e in events)  # notified before the raise
    assert (store.project_root(P) / T_DIR / "pages.json").exists()
    await other
    assert entries[-1].command == "CreateRunFolder"  # it ran after the copy
    assert not lock.locked()


async def test_regular_file_sizes_is_none_for_a_link_a_folder_and_a_missing_path(store):
    project = store.project_root(P)
    (project / S_DIR / "link.json").symlink_to("pages.json")
    (project / S_DIR / "linkdir").symlink_to("sub", target_is_directory=True)
    os.mkfifo(project / S_DIR / "pipe")
    paths = [
        f"{S_DIR}/pages.json",
        f"{S_DIR}/link.json",
        f"{S_DIR}/linkdir/notes.md",
        f"{S_DIR}/sub",
        f"{S_DIR}/pipe",
        f"{S_DIR}/gone.json",
        f"{S_DIR}/gone/deeper.json",
    ]
    sizes = store.regular_file_sizes(P, paths)
    assert sizes == {
        f"{S_DIR}/pages.json": 18,
        f"{S_DIR}/link.json": None,
        f"{S_DIR}/linkdir/notes.md": None,
        f"{S_DIR}/sub": None,
        f"{S_DIR}/pipe": None,
        f"{S_DIR}/gone.json": None,
        f"{S_DIR}/gone/deeper.json": None,
    }


# -- fix round 1 (security review of Task 5) -------------------------------


def _held_copy(monkeypatch) -> tuple[threading.Event, threading.Event]:
    """The copy's thread waits at `release` after it set `entered`."""
    original = confined.write_stream
    entered = threading.Event()
    release = threading.Event()

    def held_stream(root, relpath, source, *, max_bytes, block=1_048_576):
        entered.set()
        assert release.wait(timeout=10)
        return original(root, relpath, source, max_bytes=max_bytes, block=block)

    monkeypatch.setattr(confined, "write_stream", held_stream)
    return entered, release


async def _until(predicate, timeout: float = 5.0) -> None:
    """Poll for a positive signal; fail when it does not come."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        assert loop.time() < deadline, "the signal did not come"
        await asyncio.sleep(0.005)


def _waiters(lock: asyncio.Lock) -> int:
    """The tasks that wait at the lock."""
    return len(lock._waiters or ())


async def _start_held_copy(store, monkeypatch):
    entered, release = _held_copy(monkeypatch)
    copying = asyncio.create_task(store.apply(_copy(f"{T_DIR}/pages.json"), TARGET))
    while not entered.is_set():
        await asyncio.sleep(0.01)
    return copying, release


async def _queued(store, coro):
    """A task that has reached the project lock (it waits there)."""
    lock = store._locks[P]
    waiting = _waiters(lock)
    task = asyncio.ensure_future(coro)
    await _until(lambda: _waiters(lock) == waiting + 1)
    assert not task.done()
    return task


async def test_an_edit_and_a_redo_queued_behind_a_copy_refuse_the_redo(store, monkeypatch):
    await store.apply(WriteFile(project=P, path="files/g.md", text="one"), USER)
    undo_entry, _ = await store.undo(P, USER)
    copying, release = await _start_held_copy(store, monkeypatch)
    edit = await _queued(
        store, store.apply(WriteFile(project=P, path="files/g.md", text="two"), USER)
    )
    redo = await _queued(store, store.redo(P, USER, expect=undo_entry.id))
    release.set()
    await copying
    await edit
    with pytest.raises(PathError) as exc:
        await redo
    assert exc.value.code == "history_out_of_date"
    commands = [e.command for e in store.history(P).entries]
    assert commands[-3:] == ["Revert", "CopyRunFiles", "WriteFile"]  # no redo
    assert (store.project_root(P) / "files/g.md").read_text() == "two"


async def test_two_undos_queued_behind_a_copy_undo_one_entry(store, monkeypatch):
    await store.apply(WriteFile(project=P, path="files/a.md", text="a"), USER)
    await store.apply(WriteFile(project=P, path="files/b.md", text="b"), USER)
    copying, release = await _start_held_copy(store, monkeypatch)
    first = await _queued(store, store.undo(P, USER))
    second = await _queued(store, store.undo(P, USER))
    release.set()
    await copying
    await first
    with pytest.raises(PathError) as exc:
        await second
    assert exc.value.code == "history_out_of_date"
    project = store.project_root(P)
    assert not (project / "files/b.md").exists()
    assert (project / "files/a.md").read_text() == "a"


async def test_an_undo_queued_behind_a_copy_with_only_run_records_between_works(store, monkeypatch):
    await store.apply(WriteFile(project=P, path="files/a.md", text="a"), USER)
    edit = store.history(P).entries[-1]
    seen: list[list[str]] = []
    original = CANVAS_HANDLERS[Revert]

    def spy(tx, canvas, cmd):
        seen.append([e.command for e in cmd.later])
        return original(tx, canvas, cmd)

    monkeypatch.setitem(CANVAS_HANDLERS, Revert, spy)
    await store.apply(WriteRunState(project=P, agent="a", run_id="T", state=_state("T")), TARGET)
    copying, release = await _start_held_copy(store, monkeypatch)
    record = await _queued(
        store,
        store.apply(WriteRunState(project=P, agent="a", run_id="T", state=_state("T")), TARGET)
    )
    undo = await _queued(store, store.undo(P, USER, expect=edit.id))
    release.set()
    await copying
    await record
    entry, _ = await undo
    assert entry.undo_of == [edit.id]
    assert not (store.project_root(P) / "files/a.md").exists()
    assert seen == [["CopyRunFiles"]]  # `later` was built under the lock


async def test_a_cancel_of_every_task_during_the_copy_keeps_the_lock_to_the_end(store, monkeypatch):
    """A shutdown cancels every task (asyncio.run's cancel-all). The thread's
    future is no task, so the lock stays held while the thread writes."""
    copying, release = await _start_held_copy(store, monkeypatch)
    lock = store._locks[P]
    for task in asyncio.all_tasks():
        if task is not asyncio.current_task():
            task.cancel()
    await asyncio.sleep(0.05)
    assert not copying.done()
    assert lock.locked()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await copying
    assert store.history(P).entries[-1].command == "CopyRunFiles"
    assert not lock.locked()


async def test_a_target_that_is_a_hard_link_of_a_run_record_is_refused(store):
    project = store.project_root(P)
    await store.apply(WriteRunState(project=P, agent="a", run_id="T", state=_state("T")), TARGET)
    record = (project / T_DIR / "run.json").read_bytes()
    # An alias of the record (an 8.3 name on a Windows mount is one more).
    os.link(project / T_DIR / "run.json", project / T_DIR / "alias.json")
    (project / S_DIR / "alias.json").write_text("not a record")
    with pytest.raises(PathError) as exc:
        await store.apply(_copy(f"{T_DIR}/alias.json"), TARGET)
    assert exc.value.code == "out_of_scope"
    assert (project / T_DIR / "run.json").read_bytes() == record


async def test_a_temp_name_is_refused_as_a_target_and_as_a_source(store):
    project = store.project_root(P)
    for name in ("pages.json.tmp", ".wocai-0123456789abcdef.tmp", "notes.md~"):
        (project / S_DIR / name).write_text("an in-flight write")
        with pytest.raises(PathError) as exc:
            await store.apply(_copy(f"{T_DIR}/{name}"), TARGET)
        assert exc.value.code == "invalid_name"
        assert name in str(exc.value)
    (project / S_DIR / ".reorder-x").mkdir()
    (project / S_DIR / ".reorder-x" / "a.md").write_text("held")
    with pytest.raises(PathError):
        await store.apply(_copy(f"{T_DIR}/.reorder-x/a.md"), TARGET)
    assert _target_files(store) == []


async def test_regular_file_sizes_is_none_for_a_path_over_the_system_limit(store):
    long = "/".join(["d" * 250] * 20)  # every segment is legal; the whole is too long
    assert store.regular_file_sizes(P, [f"{S_DIR}/{long}"]) == {f"{S_DIR}/{long}": None}


async def test_a_write_that_fails_names_the_file_it_copied(store, monkeypatch):
    """Pass 8 Task 7: a full disk names no file, and the reason of the run
    whose copy failed must name it."""

    def full_disk(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(confined, "write_stream", full_disk)
    with pytest.raises(OSError) as exc:
        await store.apply(_copy(f"{T_DIR}/pages.json"), TARGET)
    assert exc.value.errno == errno.ENOSPC
    assert exc.value.strerror == f"{S_DIR}/pages.json could not be copied: No space left on device"
