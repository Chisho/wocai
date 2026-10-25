"""Pass 8 (design §D8, C24–C26 as Q1 changed them, C29, case 13): Save a
copy keeps one file as it is on disk as a dated copy in files/. The stamp
in the name is the browser's local time, sent in the request; the server
checks only its form. One copy is one entry of the user that Undo removes.
"""

from __future__ import annotations

import asyncio
import os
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
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    DeleteRun,
    SaveCopy,
    UpdateAgentSettings,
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


async def test_a_file_that_grows_after_the_stat_is_still_refused(store, monkeypatch):
    """The read is capped at the limit plus one byte, so the fstat cannot be
    trusted past the limit."""
    root = store.project_root("demo")
    (root / "files" / "grows.bin").write_bytes(b"123456789")
    monkeypatch.setattr(file_commands, "IMPORT_FILE_MAX_BYTES", 4)
    real_fstat = os.fstat

    class Small:
        def __init__(self, info):
            self.st_mode = info.st_mode
            self.st_size = 1

    monkeypatch.setattr(file_commands.os, "fstat", lambda *args, **kw: Small(real_fstat(*args, **kw)))
    with pytest.raises(PathError) as exc:
        await store.apply(save("files/grows.bin"), USER)
    assert exc.value.code == "file_too_large"
    assert names(root / "files") == ["grows.bin"]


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
    await store.apply(save(), USER)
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
    await asyncio.sleep(0.3)
    try:
        yield store
    finally:
        stop.set()
        await asyncio.wait([task], timeout=5)


async def test_the_watcher_records_no_second_entry(store_with_watcher):
    store = store_with_watcher
    before = len(store.history("demo").entries)
    await store.apply(save(), USER)
    await asyncio.sleep(0.8)
    entries = store.history("demo").entries
    assert len(entries) == before + 1
    assert not any(entry.author.kind == "disk_edit" for entry in entries)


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
    assert "stamp must be the local date and time as YYYY-MM-DD-HHMM" in bad.json()["detail"][0]["msg"]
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
