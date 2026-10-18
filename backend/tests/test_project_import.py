"""Pass 5 Task 8 (H1, H2, L1, L3, I1, I5): the import writer. An import reads
an attacker's zip and writes it into a hidden staging folder in the projects
root, through `confined` only, with fixed modes. Then one synchronous step
moves the folder to a new project id. The filesystem is the observable
surface: each test looks at the real folders in a temp projects root."""

from __future__ import annotations

import asyncio
import errno
import hashlib
import io
import json
import os
import stat
import struct
import threading
import zipfile
import zlib
from pathlib import Path
from typing import Callable

import pytest

from tests.transfer_fixtures import USER, demo, export_zip  # noqa: F401  (pytest fixture)
from tests.worker_harness import worker_client
from tests.zip_helpers import DEFAULT_MANIFEST, ZipSpec, make_zip, patch_bytes
from wocai.store import transfer_format
from wocai.store.commands import CreateProject, WriteFile
from wocai.runtime.environment import EnvironmentManager
from wocai.store.commands import files as file_commands
from wocai.store.commands.files import ImportProject, import_os_errors, numbered_project_id
from wocai.store.config import ConfigStore
from wocai.store.paths import MAX_PROJECT_ID_LENGTH, STAGING_DIR, PathError
from wocai.store.project_import import ImportedAgent, drop_pins_header
from wocai.store.store import _PINS_HEAD, ProjectStore
from wocai.store.watcher import _WATCHER, ProjectWatcher
from wocai.worker.schema import PINS_HEADER

CANVAS = b'{"version": 2, "nodes": [], "edges": []}'
SETTINGS = {
    "model": "glm",
    "budgets": {"stage_token_budget": None, "max_iterations": None},
    "outputs": [{"name": "report.md", "description": "", "pin": None}],
}


@pytest.fixture
def store(demo: ProjectStore) -> ProjectStore:  # noqa: F811
    return demo


@pytest.fixture
async def demo_zip(store: ProjectStore) -> bytes:
    (store.project_root("demo") / "files" / "notes.md").write_text("# Notes\n", encoding="utf-8")
    return await export_zip(store)


# -- helpers -------------------------------------------------------------------


def staging_area(store: ProjectStore) -> Path:
    return store.projects_root / STAGING_DIR


def staging_left(store: ProjectStore) -> list[str]:
    area = staging_area(store)
    return sorted(p.name for p in area.iterdir()) if area.is_dir() else []


def zip_files(data: bytes, project: str = "demo") -> dict[str, bytes]:
    """The files of an export, by project-relative path."""
    found: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for info in zf.infolist():
            if info.is_dir() or info.filename == transfer_format.EXPORT_MANIFEST:
                continue
            found[info.filename.removeprefix(f"{project}/")] = zf.read(info)
    return found


def tree(root: Path) -> dict[str, str]:
    """Every name under `root` (history/ left out), with its kind."""
    found: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root).as_posix()
        if rel == "history" or rel.startswith("history/"):
            continue
        for name in dirnames:
            found[f"{rel}/{name}".removeprefix("./")] = "dir"
        for name in filenames:
            found[f"{rel}/{name}".removeprefix("./")] = "file"
    return {k: v for k, v in found.items() if k != "history"}


def set_directory_size(data: bytes, name: str, size: int) -> bytes:
    """The zip with the uncompressed size of one entry changed in the central
    directory only (the size that `zipfile` and the plan read)."""
    patched = bytearray(data)
    at = patched.rfind(b"PK\x05\x06")
    count = struct.unpack_from("<H", patched, at + 10)[0]
    pos = struct.unpack_from("<L", patched, at + 16)[0]
    for _ in range(count):
        n, e, c = struct.unpack_from("<3H", patched, pos + 28)
        if bytes(patched[pos + 46 : pos + 46 + n]).decode("utf-8") == name:
            struct.pack_into("<L", patched, pos + 24, size)
            return bytes(patched)
        pos += 46 + n + e + c
    raise ValueError(f"no entry {name!r}")


class GatedUpload(io.BytesIO):
    """An upload whose `read` stops, once `when()` is true, until the test
    releases it. It counts the reads after the release."""

    def __init__(self, data: bytes, when: Callable[[], bool] = lambda: True) -> None:
        super().__init__(data)
        self.when = when
        self.reached = threading.Event()
        self.release = threading.Event()
        self.reads_after_release = 0

    def read(self, size: int | None = -1) -> bytes:  # type: ignore[override]
        if self.release.is_set():
            self.reads_after_release += 1
        elif self.when():
            self.reached.set()
            assert self.release.wait(10), "the test did not release the upload"
        return super().read(size)


async def wait_for(predicate: Callable[[], bool], timeout: float = 10.0) -> None:
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not predicate():
        assert loop.time() < end, "timed out"
        await asyncio.sleep(0.02)


async def refused(store: ProjectStore, data: bytes, code: str = "import_refused") -> PathError:
    with pytest.raises(PathError) as exc:
        await store.import_project(io.BytesIO(data), USER)
    assert exc.value.code == code, exc.value.message
    return exc.value


def waits_at(lock: asyncio.Lock) -> bool:
    """True when a coroutine waits to acquire `lock`. asyncio keeps the
    waiters in `_waiters` (None until the first one)."""
    return bool(lock._waiters)


def removal_threads(store: ProjectStore) -> list[threading.Thread]:
    """Record the thread of each `_remove_staging` call of `store`."""
    threads: list[threading.Thread] = []
    original = store._remove_staging

    def recorded(name: str) -> None:
        threads.append(threading.current_thread())
        original(name)

    store._remove_staging = recorded  # type: ignore[method-assign]
    return threads


def assert_nothing_left(store: ProjectStore) -> None:
    assert store.project_ids() == ["demo"]
    assert staging_left(store) == []
    assert not store._importing


# -- the round trip ------------------------------------------------------------


async def test_an_export_imports_as_a_new_project_with_the_same_files(store, demo_zip):
    demo_root = store.project_root("demo")
    requirements_in = (demo_root / "environment" / "requirements.in").read_bytes()
    header = f"{PINS_HEADER}{hashlib.sha256(requirements_in).hexdigest()}\n"
    (demo_root / "environment" / "requirements.txt").write_text(header + "six==1.16.0\n")
    (demo_root / "agents" / "x" / "workspace" / "tool.py").write_text("print('hi')\n")
    data = await export_zip(store)

    result = await store.import_project(io.BytesIO(data), USER)

    assert result.project_id == "demo-2"  # "demo" exists
    assert result.agents == [ImportedAgent(agent="x", model=None)]
    root = store.project_root("demo-2")
    exported = zip_files(data)
    assert "files/notes.md" in exported and "agents/x/workspace/tool.py" in exported
    for relpath, content in exported.items():
        written = (root / relpath).read_bytes()
        if relpath == "environment/requirements.txt":
            assert written == b"six==1.16.0\n"
        else:
            assert written == content, relpath
    settings = json.loads((root / "agents" / "x" / "agent.json").read_text())
    assert all(output["pin"] is None for output in settings["outputs"])
    assert sorted(store.project_ids()) == ["demo", "demo-2"]
    assert staging_left(store) == []
    assert not (root / "history" / "log.jsonl").exists()


async def test_every_export_of_an_odd_but_valid_project_imports(store):
    # Review Focus 1: the export's own import must take every project it writes.
    root = store.project_root("demo")
    odd = {
        "files/Résumé ünïcode.md": "NFC\n",
        "files/café.md": "NFD\n",
        "files/日本語/メモ.txt": "メモ\n",
        "agents/x/workspace/a/b/c/d/e/deep.txt": "deep\n",
        "agents/x/workspace/sub/data.csv": "a,b\n1,2\n",
    }
    for relpath, text in odd.items():
        (root / relpath).parent.mkdir(parents=True, exist_ok=True)
        (root / relpath).write_text(text, encoding="utf-8")
    (root / "files" / "empty").mkdir()
    (root / "agents" / "x" / "workspace" / "empty").mkdir()
    (root / "files" / ".env").write_text("SECRET=1\n")
    (root / "files" / "bad\x7fname.txt").write_text("del\n")
    settings = {
        "model": "glm",
        "budgets": {"stage_token_budget": None, "max_iterations": None},
        "outputs": [{"name": "report.md", "description": "", "pin": "20261017-120000-abcd"}],
        "colour": "red",
    }
    (root / "agents" / "x" / "agent.json").write_text(json.dumps(settings))
    data = await export_zip(store)

    result = await store.import_project(io.BytesIO(data), USER)

    new = store.project_root(result.project_id)
    for relpath, text in odd.items():
        assert (new / relpath).read_text(encoding="utf-8") == text, relpath
    assert (new / "files" / "empty").is_dir()
    assert (new / "agents" / "x" / "workspace" / "empty").is_dir()
    assert not (new / "files" / ".env").exists()
    assert not (new / "files" / "bad\x7fname.txt").exists()
    written = json.loads((new / "agents" / "x" / "agent.json").read_text())
    assert written["outputs"][0]["pin"] is None and "colour" not in written
    assert result.agents == [ImportedAgent(agent="x", model="glm")]
    # The imported project exports and imports again; its export names it "demo-2".
    again = await store.import_project(io.BytesIO(await export_zip(store, result.project_id)), USER)
    assert again.project_id == "demo-2-2"


@pytest.mark.parametrize(
    ("folder", "new_id"),
    [("notes.tmp", "notes-tmp"), ("draft~", "draft"), ("__pycache__", "pycache")],
)
async def test_a_project_folder_renamed_by_hand_round_trips(store, folder, new_id):
    # Ruling R9: the zip root is not a path inside the project, so the temp
    # and __pycache__ rules of a name inside it do not apply to the root.
    os.rename(store.projects_root / "demo", store.projects_root / folder)
    (store.project_root(folder) / "files" / "notes.md").write_text("# Notes\n", encoding="utf-8")
    data = await export_zip(store, folder)

    result = await store.import_project(io.BytesIO(data), USER)

    assert result.project_id == new_id
    assert (store.project_root(new_id) / "files" / "notes.md").read_text(encoding="utf-8") == "# Notes\n"
    assert staging_left(store) == []


async def test_a_project_name_with_no_letter_or_digit_refuses_the_export(store):
    os.rename(store.projects_root / "demo", store.projects_root / "日本語")
    with pytest.raises(PathError) as exc:
        await export_zip(store, "日本語")
    assert exc.value.code == "export_refused"
    assert exc.value.message == "Rename the project with letters or digits, then export."
    assert not store.exports.root.exists() or list(store.exports.root.iterdir()) == []


async def test_the_id_gets_the_next_free_number(store, demo_zip):
    first = await store.import_project(io.BytesIO(demo_zip), USER)
    second = await store.import_project(io.BytesIO(demo_zip), USER)
    assert (first.project_id, second.project_id) == ("demo-2", "demo-3")


async def test_a_free_slug_is_used_as_it_is(store):
    data = make_zip([ZipSpec("fresh/canvas.json", CANVAS)], manifest={**DEFAULT_MANIFEST, "project": "fresh"})
    result = await store.import_project(io.BytesIO(data), USER)
    assert result.project_id == "fresh"
    assert result.agents == []


async def test_a_long_id_keeps_the_limit_with_its_number(store):
    long_name = "a" * MAX_PROJECT_ID_LENGTH
    await store.apply(CreateProject(name=long_name), USER)
    result = await store.import_project(io.BytesIO(await export_zip(store, long_name)), USER)
    assert len(result.project_id) <= MAX_PROJECT_ID_LENGTH
    assert result.project_id == "a" * (MAX_PROJECT_ID_LENGTH - 2) + "-2"
    store.project_root(result.project_id)


def test_numbered_project_id_cuts_the_base_and_no_dash_doubles():
    assert numbered_project_id("demo", 2) == "demo-2"
    assert numbered_project_id("demo", 12) == "demo-12"
    base = "a" * 247 + "-bc"  # 250 characters; the cut ends at the "-"
    assert numbered_project_id(base, 2) == "a" * 247 + "-2"
    assert len(numbered_project_id("b" * 250, 1000)) == MAX_PROJECT_ID_LENGTH


def test_the_import_command_takes_only_a_staging_name():
    ImportProject(staging="0" * 32, staging_identity=(1, 2), name="demo")
    for bad in ("../demo", "A" * 32, "0" * 31, "0" * 33, "0" * 31 + "/"):
        with pytest.raises(ValueError):
            ImportProject(staging=bad, staging_identity=(1, 2), name="demo")
    with pytest.raises(ValueError):
        ImportProject(staging="0" * 32, name="demo")  # the identity is required
    command = ImportProject(staging="0" * 32, staging_identity=(1, 2), name="My Demo")
    assert command.locked_projects() == ("my-demo",)


async def test_the_new_project_has_an_empty_history_and_no_chat_or_runs(store):
    root = store.project_root("demo")
    run = root / "agents" / "x" / "runs" / "20261017-120000-abcd"
    run.mkdir(parents=True)
    (run / "run-report.md").write_text("# Report\n")
    (root / "assistant").mkdir(exist_ok=True)
    (root / "assistant" / "memory.md").write_text("remember\n")
    (root / "files" / "a.md").write_text("a\n")
    await store.apply(WriteFile(project="demo", path="files/b.md", text="b\n"), USER)
    assert store.history_status("demo").undo is not None

    result = await store.import_project(io.BytesIO(await export_zip(store)), USER)

    pid = result.project_id
    new = store.project_root(pid)
    assert store.history_status(pid).undo is None
    assert store.history(pid).entries == []
    assert not (new / "assistant").exists()
    assert list((new / "agents" / "x" / "runs").iterdir()) == []
    assert not (new / "history" / "log.jsonl").exists()


async def test_the_import_makes_the_parts_a_project_needs(store, demo_zip):
    data = make_zip(
        [ZipSpec("demo/canvas.json", CANVAS), ZipSpec("demo/agents/y/agent.json", json.dumps(SETTINGS).encode())]
    )
    result = await store.import_project(io.BytesIO(data), USER)
    new = store.project_root(result.project_id)
    for folder in ("files", "agents", "environment", "history", "agents/y/runs"):
        assert (new / folder).is_dir(), folder
    assert result.agents == [ImportedAgent(agent="y", model="glm")]


async def test_files_get_0644_and_folders_0755_whatever_the_zip_says(store):
    specs = [
        ZipSpec("demo/", mode=0o40700, method=zipfile.ZIP_STORED),
        ZipSpec("demo/canvas.json", CANVAS, mode=0o100777),
        ZipSpec("demo/files/", mode=0o40700, method=zipfile.ZIP_STORED),
        ZipSpec("demo/files/a.txt", b"a", mode=0o100777),
        ZipSpec("demo/files/run.sh", b"#!/bin/sh\n", mode=0o104755),
        ZipSpec("demo/agents/x/agent.json", json.dumps(SETTINGS).encode(), mode=0o100600),
        ZipSpec("demo/agents/x/workspace/deep/", mode=0o40700, method=zipfile.ZIP_STORED),
        ZipSpec("demo/environment/requirements.in", b"six\n", mode=0o100666),
    ]
    old = os.umask(0o077)  # the modes come from fchmod, not from the umask
    try:
        result = await store.import_project(io.BytesIO(make_zip(specs)), USER)
    finally:
        os.umask(old)
    new = store.project_root(result.project_id)
    names = tree(new)
    assert "files/run.sh" in names and "agents/x/workspace/deep" in names
    assert "agents/x/runs" in names
    for relpath, what in names.items():
        mode = stat.S_IMODE(os.lstat(new / relpath).st_mode)
        assert mode == (0o755 if what == "dir" else 0o644), (relpath, oct(mode))
    assert stat.S_IMODE(os.lstat(new).st_mode) == 0o755
    assert stat.S_IMODE(os.lstat(new / "history").st_mode) == 0o755


# -- damaged or lying entries ----------------------------------------------------


async def test_a_damaged_entry_leaves_no_project_and_no_staging_folder(store):
    content = b"a line that only this file holds\n" * 40
    (store.project_root("demo") / "files" / "notes.md").write_bytes(content)
    data = await export_zip(store)
    crc = zlib.crc32(content)
    bad = patch_bytes(data, struct.pack("<L", crc), struct.pack("<L", crc ^ 0xFFFFFFFF))

    error = await refused(store, bad)

    assert "files/notes.md" in error.message and "damaged" in error.message
    assert_nothing_left(store)


@pytest.mark.parametrize("change", [-100, 100], ids=["larger than said", "smaller than said"])
async def test_an_entry_larger_than_its_directory_says_is_refused_while_written(store, change):
    content = os.urandom(3000)
    (store.project_root("demo") / "files" / "big.bin").write_bytes(content)
    data = set_directory_size(await export_zip(store), "demo/files/big.bin", len(content) + change)

    error = await refused(store, data)

    assert "files/big.bin" in error.message
    assert_nothing_left(store)


async def test_a_file_over_the_files_panel_limit_imports_as_a_project(store, monkeypatch):
    # The user's decision of 2026-10-18: a project import has its own limits
    # (256 MiB a file, 1 GiB in all), not the Files panel's.
    content = os.urandom(3000)
    (store.project_root("demo") / "files" / "big.bin").write_bytes(content)
    data = await export_zip(store)
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 100)
    monkeypatch.setattr(file_commands, "IMPORT_TOTAL_MAX_BYTES", 100)

    result = await store.import_project(io.BytesIO(data), USER)

    assert (store.project_root(result.project_id) / "files" / "big.bin").read_bytes() == content


async def test_a_file_over_the_project_file_limit_is_refused_while_written(store, monkeypatch):
    (store.project_root("demo") / "files" / "big.bin").write_bytes(os.urandom(3000))
    data = await export_zip(store)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", 2000)

    error = await refused(store, data, "import_too_large")

    assert "files/big.bin" in error.message
    assert_nothing_left(store)


async def test_an_import_over_the_project_total_limit_is_refused(store, monkeypatch):
    (store.project_root("demo") / "files" / "big.bin").write_bytes(os.urandom(3000))
    data = await export_zip(store)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", 2000)

    await refused(store, data, "import_too_large")

    assert_nothing_left(store)


async def test_an_empty_zip_or_no_zip_is_refused(store):
    await refused(store, b"PK\x05\x06" + b"\x00" * 18)
    await refused(store, b"this is not a zip")
    assert_nothing_left(store)


async def test_a_name_with_no_usable_characters_is_refused_before_staging(store):
    data = make_zip([ZipSpec("日本/canvas.json", CANVAS)], manifest={**DEFAULT_MANIFEST, "project": "日本"})
    error = await refused(store, data)
    assert "日本" in error.message
    assert_nothing_left(store)


async def test_a_nested_zip_is_written_as_one_file(store):
    inner = make_zip([ZipSpec("demo/canvas.json", CANVAS)])
    (store.project_root("demo") / "files" / "inner.zip").write_bytes(inner)
    result = await store.import_project(io.BytesIO(await export_zip(store)), USER)
    new = store.project_root(result.project_id)
    assert (new / "files" / "inner.zip").read_bytes() == inner
    assert sorted(p.name for p in (new / "files").iterdir()) == ["inner.zip"]


# -- the pins header (H1) --------------------------------------------------------


async def test_an_imported_requirements_txt_header_is_not_trusted(store):
    demo_root = store.project_root("demo")
    requirements_in = (demo_root / "environment" / "requirements.in").read_bytes()
    header = f"{PINS_HEADER}{hashlib.sha256(requirements_in).hexdigest()}\n"
    (demo_root / "environment" / "requirements.txt").write_text(header + "six==1.16.0\n")
    assert store.read_environment("demo").txt_in_sha256 is not None  # the sender's header matches

    result = await store.import_project(io.BytesIO(await export_zip(store)), USER)

    root = store.project_root(result.project_id)
    assert not (root / "environment/requirements.txt").read_text().startswith(PINS_HEADER)
    assert store.read_environment(result.project_id).txt_in_sha256 is None
    assert (root / "environment/requirements.in").read_bytes() == requirements_in


def test_drop_pins_header_removes_only_a_first_line_that_is_the_header():
    sha = "0" * 64
    assert drop_pins_header(f"{PINS_HEADER}{sha}\nsix\n".encode()) == b"six\n"
    assert drop_pins_header(f"{PINS_HEADER}{sha}".encode()) == b""
    assert drop_pins_header(f"{PINS_HEADER}not a hash\r\nsix\n".encode()) == b"six\n"
    assert drop_pins_header(b"six\n" + f"{PINS_HEADER}{sha}\n".encode()) == b"six\n" + f"{PINS_HEADER}{sha}\n".encode()
    assert drop_pins_header(b"") == b""


# -- the watcher (I1, Review Focus 4) --------------------------------------------


async def test_the_import_makes_no_watcher_entry_live_or_at_startup(store, demo_zip):
    projects = store.projects_root
    watcher = ProjectWatcher(
        store=store,
        projects_root=projects,
        live_run_for=lambda project, agent: None,
        live_runs=lambda project: set(),
        force_polling=True,
        poll_ms=100,
        debounce_ms=50,
    )
    stop = asyncio.Event()
    task = asyncio.create_task(watcher.run(stop))
    await asyncio.sleep(0.4)  # let awatch arm
    try:
        result = await store.import_project(io.BytesIO(demo_zip), USER)
        await asyncio.sleep(1.0)  # several polls see the new project
    finally:
        stop.set()
        done, _ = await asyncio.wait([task], timeout=5)
        assert task in done, "the watcher did not stop"
    pid = result.project_id
    assert store.history_status(pid).undo is None

    root = store.project_root(pid)
    every = [
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and p.relative_to(root).parts[0] != "history"
    ]
    assert "files/notes.md" in every
    await watcher.reconcile_all()
    await watcher._reconcile(pid, every, _WATCHER)
    assert store.history_status(pid).undo is None

    # A restart: a new store reads the mirror that the import wrote.
    restarted = ProjectStore(projects_root=projects)
    again = ProjectWatcher(
        store=restarted,
        projects_root=projects,
        live_run_for=lambda project, agent: None,
        live_runs=lambda project: set(),
        force_polling=False,
        poll_ms=200,
    )
    await again.reconcile_all()
    assert restarted.history_status(pid).undo is None
    assert restarted.history(pid).entries == []


# -- one import at a time, cancel, staging --------------------------------------


async def test_a_second_import_while_one_runs_is_refused(store, demo_zip):
    upload = GatedUpload(demo_zip)
    first = asyncio.create_task(store.import_project(upload, USER))
    assert await asyncio.to_thread(upload.reached.wait, 10)

    error = await refused(store, demo_zip, code="import_busy")
    assert "Another project import is running" in error.message

    upload.release.set()
    result = await first
    assert result.project_id == "demo-2"
    assert not store._importing
    assert (await store.import_project(io.BytesIO(demo_zip), USER)).project_id == "demo-3"


async def test_a_cancelled_import_stops_its_thread_and_leaves_no_staging_folder(store):
    # Review Focus 2: the thread runs on after the coroutine is cancelled.
    root = store.project_root("demo")
    for index in range(60):
        (root / "files" / f"f{index:02}.txt").write_text(f"file {index}\n" * 50)
    data = await export_zip(store)
    area = staging_area(store)
    upload = GatedUpload(data, when=lambda: area.is_dir() and any(area.iterdir()))
    task = asyncio.create_task(store.import_project(upload, USER))
    assert await asyncio.to_thread(upload.reached.wait, 10)
    assert len(staging_left(store)) == 1  # the thread writes its staging folder now

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert store._importing  # the thread still holds the import
    await refused(store, data, code="import_busy")

    upload.release.set()
    await wait_for(lambda: not store._importing)
    assert upload.reads_after_release < 10  # it stopped; it did not read the 60 files
    assert_nothing_left(store)
    assert (await store.import_project(io.BytesIO(data), USER)).project_id == "demo-2"
    assert staging_left(store) == []


async def test_a_cancel_after_the_thread_ended_removes_the_staging_folder(store, demo_zip):
    upload = GatedUpload(demo_zip, when=lambda: False)
    threads = removal_threads(store)
    lock = store._locks["demo"]
    await lock.acquire()  # the final move waits for the lock
    try:
        task = asyncio.create_task(store.import_project(upload, USER))
        await wait_for(lambda: waits_at(lock))  # the thread ended; apply waits at the lock
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        lock.release()
    assert_nothing_left(store)
    assert threads and threading.main_thread() not in threads  # never on the event loop


async def test_a_cancel_that_comes_as_the_thread_ends_removes_its_staging_folder(store):
    # The done callback of a cancelled import: the thread made its staging
    # folder and ended with no error, so the callback removes the folder.
    name, staging, identity = store._new_staging()
    (staging / "canvas.json").write_bytes(CANVAS)
    threads = removal_threads(store)
    store._importing = True
    loop = asyncio.get_running_loop()
    work = loop.create_future()
    work.set_result((name, identity, None))
    store._end_cancelled_import(work)
    assert store._importing  # until the removal in its thread has ended
    await wait_for(lambda: not store._importing)
    assert_nothing_left(store)
    assert threads and threading.main_thread() not in threads
    failed = loop.create_future()
    failed.set_exception(PathError("import_refused", "damaged"))
    store._importing = True
    store._end_cancelled_import(failed)  # the error is taken, not logged as lost
    assert not store._importing


async def test_the_staging_folder_is_never_a_project_during_an_import(store, demo_zip):
    area = staging_area(store)
    upload = GatedUpload(demo_zip, when=lambda: area.is_dir() and any(area.iterdir()))
    task = asyncio.create_task(store.import_project(upload, USER))
    assert await asyncio.to_thread(upload.reached.wait, 10)
    try:
        [name] = staging_left(store)
        assert (area / name / "canvas.json").is_file() or (area / name).is_dir()
        assert store.project_ids() == ["demo"]
        assert [p.id for p in store.list_projects(set(), set())] == ["demo"]
        for project_id in (STAGING_DIR, f"{STAGING_DIR}/{name}"):
            with pytest.raises(PathError):
                store.project_root(project_id)
    finally:
        upload.release.set()
    assert (await task).project_id == "demo-2"
    assert staging_left(store) == []


async def test_a_link_at_the_staging_folder_refuses_the_import(store, demo_zip, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    staging_area(store).symlink_to(target, target_is_directory=True)

    error = await refused(store, demo_zip, code="path_outside_project")

    assert STAGING_DIR in error.message
    assert list(target.iterdir()) == []
    assert store.project_ids() == ["demo"]
    assert not store._importing


async def test_a_file_at_the_staging_folder_refuses_the_import(store, demo_zip):
    staging_area(store).write_text("not a folder")
    await refused(store, demo_zip, code="path_outside_project")
    assert store.project_ids() == ["demo"]
    assert not store._importing


async def test_the_sweep_removes_a_staging_folder_that_a_crash_left(store, tmp_path):
    assert store.sweep_staging() == 0  # no staging area yet
    area = staging_area(store)
    left = area / ("a" * 32)
    (left / "files").mkdir(parents=True)
    (left / "files" / "x.txt").write_text("x")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    (area / ("b" * 32)).symlink_to(outside, target_is_directory=True)

    assert store.sweep_staging() == 2

    assert list(area.iterdir()) == []
    assert (outside / "keep.txt").read_text() == "keep"
    assert store.project_ids() == ["demo"]


async def test_the_sweep_follows_no_link_at_the_staging_folder(store, tmp_path):
    outside = tmp_path / "outside"
    (outside / ("a" * 32)).mkdir(parents=True)
    staging_area(store).symlink_to(outside, target_is_directory=True)
    assert store.sweep_staging() == 0
    assert (outside / ("a" * 32)).is_dir()


# -- fix round 1 -----------------------------------------------------------------


def header_line(sha: str, ending: str) -> str:
    return f"{PINS_HEADER}{sha}{ending}"


@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["LF", "CRLF"])
@pytest.mark.parametrize("count", [2, 3])
async def test_a_requirements_txt_with_several_header_lines_reads_stale(store, count, ending):
    # H1: every header line at the start goes, so no later one becomes the
    # first line and makes the sender's pins current.
    demo_root = store.project_root("demo")
    in_sha = hashlib.sha256((demo_root / "environment" / "requirements.in").read_bytes()).hexdigest()
    pins = header_line(in_sha, "\n") + header_line(in_sha, ending) * (count - 1) + "six==1.16.0\n"
    (demo_root / "environment" / "requirements.txt").write_bytes(pins.encode())

    result = await store.import_project(io.BytesIO(await export_zip(store)), USER)

    pid = result.project_id
    written = (store.project_root(pid) / "environment" / "requirements.txt").read_bytes()
    assert written == b"six==1.16.0\n"
    assert _PINS_HEAD.match(written) is None
    facts = store.read_environment(pid)
    assert facts.in_sha256 == in_sha and facts.txt_in_sha256 is None
    manager = EnvironmentManager(
        store=store, worker=worker_client(),
        config=ConfigStore(config_root=store.projects_root.parent / "config"), busy=lambda p: None,
    )
    assert (await manager.view(pid)).state == "stale"


def test_drop_pins_header_removes_every_header_line_at_the_start():
    sha = "0" * 64
    head = f"{PINS_HEADER}{sha}\n".encode()
    assert drop_pins_header(head + head + b"requests==2.0\n") == b"requests==2.0\n"
    assert drop_pins_header(head * 3) == b""
    assert drop_pins_header(head + f"{PINS_HEADER}{sha}\r\n".encode() + b"six\n") == b"six\n"
    assert drop_pins_header(head + b"six\n" + head) == b"six\n" + head


async def test_the_sweep_goes_on_past_a_folder_it_cannot_remove(store):
    area = staging_area(store)
    locked = area / ("c" * 32)
    locked.mkdir(parents=True)
    (locked / "x.txt").write_text("x")
    other = area / ("d" * 32)
    other.mkdir()
    (other / "y.txt").write_text("y")
    locked.chmod(0o555)  # a script can do this: the app and the worker are one uid
    try:
        assert store.sweep_staging() == 1
        assert sorted(p.name for p in area.iterdir()) == ["c" * 32]
    finally:
        locked.chmod(0o755)


async def test_a_staging_folder_swapped_before_the_move_refuses_the_import(store, demo_zip):
    area = staging_area(store)
    lock = store._locks["demo"]
    await lock.acquire()  # the final move waits for the lock
    try:
        task = asyncio.create_task(store.import_project(io.BytesIO(demo_zip), USER))
        await wait_for(lambda: waits_at(lock))  # the thread ended; apply waits at the lock
        [name] = staging_left(store)
        os.rename(area / name, area / "moved")  # a script swaps the folder
        (area / name).mkdir()
        (area / name / "canvas.json").write_bytes(CANVAS)
    finally:
        lock.release()
    with pytest.raises(PathError) as exc:
        await task
    assert exc.value.code == "import_blocked", exc.value.message
    assert "replaced" in exc.value.message
    assert store.project_ids() == ["demo"]
    assert staging_left(store) == ["moved"]  # the swapped-in folder is removed
    assert not store._importing


async def test_a_staging_area_the_app_cannot_write_refuses_the_import(store, demo_zip):
    area = staging_area(store)
    area.mkdir()
    area.chmod(0o555)
    try:
        error = await refused(store, demo_zip, code="import_blocked")
    finally:
        area.chmod(0o755)
    assert STAGING_DIR in error.message and "permission" in error.message
    assert_nothing_left(store)


async def test_a_name_a_script_put_in_the_staging_folder_refuses_the_import(store, demo_zip):
    area = staging_area(store)
    upload = GatedUpload(demo_zip, when=lambda: area.is_dir() and any(area.iterdir()))
    task = asyncio.create_task(store.import_project(upload, USER))
    assert await asyncio.to_thread(upload.reached.wait, 10)
    [name] = staging_left(store)
    planted = 0
    for relpath in zip_files(demo_zip):
        target = area / name / relpath
        if target.parent.is_dir() and not target.exists():
            target.write_text("a script was here")
            planted += 1
    assert planted
    upload.release.set()
    with pytest.raises(PathError) as exc:
        await task
    assert exc.value.code == "import_blocked", exc.value.message
    assert "another program" in exc.value.message
    assert_nothing_left(store)


@pytest.mark.parametrize(
    ("number", "code"),
    [
        (errno.ENOSPC, "import_no_space"),
        (errno.EDQUOT, "import_no_space"),
        (errno.EACCES, "import_blocked"),
        (errno.EPERM, "import_blocked"),
        (errno.EROFS, "import_blocked"),
        (errno.EEXIST, "import_blocked"),
    ],
)
def test_import_os_errors_gives_each_errno_a_code(number, code):
    with pytest.raises(PathError) as exc:
        with import_os_errors("files/bad\x7fname.txt"):
            raise OSError(number, os.strerror(number))
    assert exc.value.code == code
    assert "\x7f" not in exc.value.message


def test_import_os_errors_lets_other_errors_through():
    with pytest.raises(OSError) as exc:
        with import_os_errors("files/a.txt"):
            raise OSError(errno.EIO, "I/O error")
    assert exc.value.errno == errno.EIO


async def test_a_folder_that_appears_at_the_new_id_is_a_name_conflict(store, demo_zip, monkeypatch):
    # The L1 limit: a script makes a folder at the id between the check and
    # the rename. A folder with a file in it is not replaced.
    monkeypatch.setattr(file_commands, "_free_id", lambda root_fd, base: "demo")
    error = await refused(store, demo_zip, code="name_conflict")
    assert "demo" in error.message
    assert_nothing_left(store)


def test_the_new_status_codes_are_mapped():
    from wocai.main import _STATUS_FOR_CODE

    assert _STATUS_FOR_CODE["import_busy"] == 409
    assert _STATUS_FOR_CODE["import_blocked"] == 409
    assert _STATUS_FOR_CODE["import_no_space"] == 507
