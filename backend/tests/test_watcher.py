import asyncio
import hashlib
from pathlib import Path

import pytest
from watchfiles import Change

from tests.junctions import make_junction
from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import CreateAgent, CreateProject, CreateStage, ReconcileDiskChange, WriteFile
from wocai.store.config import Defaults
from wocai.store.paths import STAGING_DIR
from wocai.store.store import ProjectStore
from wocai.store.watcher import ProjectWatcher

USER = Author()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    events: list[dict] = []

    async def on_change(project_id, info):
        events.append(info)

    store = ProjectStore(projects_root=projects, on_change=on_change)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="a"), USER)
    live: dict[str, str | None] = {}
    live_ids: set[str] = set()
    turns: dict[str, str] = {}
    watcher = ProjectWatcher(
        store=store,
        projects_root=projects,
        live_run_for=lambda project, agent: live.get(agent),
        live_runs=lambda project: set(live_ids),
        live_turn_for=lambda project: turns.get(project),
        force_polling=False,
        poll_ms=200,
        debounce_ms=100,
    )
    stop = asyncio.Event()
    task = asyncio.create_task(watcher.run(stop))
    await asyncio.sleep(0.3)  # let awatch arm
    try:
        yield store, projects / "demo", events, live, watcher, live_ids, turns
    finally:
        stop.set()
        done, _ = await asyncio.wait([task], timeout=5)
        assert task in done, "the watcher did not stop"
        task.result()


async def wait_for(predicate, timeout=5.0):
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.05)
    return False


async def test_an_external_edit_becomes_a_disk_edit_entry_with_before_content(world):
    store, root, events, _, _, _, _ = world
    rules = root / "agents/x/workflow/10-a/rules.md"
    old = rules.read_bytes()
    rules.write_bytes("# Stage 10 — edited in VS Code\n".encode("utf-8"))
    assert await wait_for(lambda: any(e.author.kind == "disk_edit" for e in store.history("demo").entries))
    entry = store.history("demo").entries[-1]
    assert entry.command == "ReconcileDiskChange" and entry.author.id == "watcher"
    assert entry.paths == ["agents/x/workflow/10-a/rules.md"]
    op = entry.files[-1]
    assert op.before == sha(old) and op.captured and entry.reversible
    assert store.history("demo").blobs.get(op.before) == old
    assert any(i["command"] == "ReconcileDiskChange" and "agents/x/workflow/10-a/rules.md" in i["changed_paths"] for i in events)


async def test_an_edit_in_the_staging_folder_is_no_entry(world):
    store, root, events, _, watcher, _, _ = world
    path = root.parent / STAGING_DIR / ("ab" * 16) / "files" / "a.txt"
    path.parent.mkdir(parents=True)
    path.write_text("staged", encoding="utf-8")
    before = len(events)
    await watcher._handle({(Change.added, str(path))})
    assert len(events) == before
    assert store.project_ids() == ["demo"]


async def test_the_apps_own_write_is_not_echoed_as_a_disk_edit(world):
    store, root, events, _, _, _, _ = world
    await store.apply(WriteFile(project="demo", path="agents/x/soul.md", text="# x\nmine\n"), USER)
    await asyncio.sleep(0.8)
    assert not any(e.author.kind == "disk_edit" for e in store.history("demo").entries)


async def test_a_new_file_and_a_deleted_file_are_entries_and_canvas_changes(world):
    store, root, events, _, _, _, _ = world
    (root / "files" / "dropped.csv").write_bytes(b"a,b\n")
    # `not_on_canvas` reads disk and is true at once; the entry is what the watcher adds.
    assert await wait_for(lambda: any(e.paths == ["files/dropped.csv"] for e in store.history("demo").entries))
    assert "files/dropped.csv" in store.get_project("demo").not_on_canvas
    entry = store.history("demo").entries[-1]
    assert entry.files[-1].before is None and entry.reversible
    assert events[-1]["canvas_changed"] is True
    (root / "agents/x/workflow/10-a/rules.md").unlink()
    # The same: the stage reads as missing the moment the file is gone.
    assert await wait_for(lambda: any(e.paths == ["agents/x/workflow/10-a/rules.md"] and e.files[-1].after is None
                                      for e in store.history("demo").entries))
    assert any(n.type == "stage" and n.status == "missing" for n in store.get_project("demo").canvas.nodes)
    deleted = store.history("demo").entries[-1]
    assert deleted.files[-1].after is None and deleted.files[-1].captured
    assert events[-1]["canvas_changed"] is True
    await store.undo("demo", USER)
    assert (root / "agents/x/workflow/10-a/rules.md").is_file()
    assert all(n.status == "ok" for n in store.get_project("demo").canvas.nodes if n.type == "stage")


async def test_a_template_edit_in_vs_code_shows_the_new_output_and_is_undoable(world):
    """D2: the output template is read from agent.json when the canvas is
    read — no reconcile code turns the edit into nodes. The edit is an
    ordinary disk-edit entry, and the frame says the canvas changed, so the
    UI refreshes the docked Outputs."""
    store, root, events, _, _, _, _ = world
    settings = root / "agents/x/agent.json"
    old = settings.read_bytes()
    settings.write_text(
        '{"model": null, "time_limit_minutes": null, "outputs": [{"name": "summary.md", "description": "One page."}]}',
        encoding="utf-8",
    )
    assert await wait_for(lambda: any(e.paths == ["agents/x/agent.json"] for e in store.history("demo").entries))
    entry = store.history("demo").entries[-1]
    assert entry.author.kind == "disk_edit" and entry.reversible
    frame = next(i for i in reversed(events) if i["command"] == "ReconcileDiskChange")
    assert frame["canvas_changed"] is True
    outputs = [n for n in store.get_project("demo").canvas.nodes if n.type == "output"]
    assert [(n.label, n.description, n.status) for n in outputs] == [("summary.md", "One page.", "placeholder")]
    await store.undo("demo", USER)
    assert settings.read_bytes() == old
    assert [n for n in store.get_project("demo").canvas.nodes if n.type == "output"] == []


async def test_a_change_under_runs_refreshes_the_canvas_but_is_no_entry(world):
    store, root, events, _, _, _, _ = world
    before = len(store.history("demo").entries)
    (root / "agents/x/runs/r1").mkdir(parents=True)
    (root / "agents/x/runs/r1/out.csv").write_bytes(b"x")
    assert await wait_for(lambda: any(i["command"] == "ReconcileDiskChange" and "agents/x/runs/r1/out.csv" in i["changed_paths"] for i in events))
    assert len(store.history("demo").entries) == before


async def test_a_workspace_change_during_a_live_run_is_attributed_to_the_run(world):
    store, root, events, live, _, _, _ = world
    live["x"] = "20260916-100000"
    (root / "agents/x/workspace/scratch.py").write_bytes(b"print(1)\n")
    assert await wait_for(lambda: any(e.paths == ["agents/x/workspace/scratch.py"] for e in store.history("demo").entries))
    entry = store.history("demo").entries[-1]
    assert entry.author == Author(kind="agent_run", id="20260916-100000")
    assert not entry.reversible


async def test_a_disk_edit_during_a_run_names_the_run(world):
    """BUG-020: a script's write outside its workspace looks like an editor's;
    the entry says a run was in flight when it was recorded."""
    store, root, events, live, watcher, live_ids, _ = world
    live_ids.add("20260918-101010")
    (root / "files" / "late.md").write_text("from a script, maybe", encoding="utf-8")
    await asyncio.sleep(1.0)
    entry = store.history("demo").entries[-1]
    assert entry.author.kind == "disk_edit"
    assert entry.during_runs == ["20260918-101010"]


async def test_the_startup_scan_finds_an_edit_made_while_the_app_was_off(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    (projects / "demo" / "files" / "a.md").write_text("edited offline")
    watcher = ProjectWatcher(store=store, projects_root=projects, live_run_for=lambda p, a: None, live_runs=lambda p: set(), live_turn_for=lambda p: None, force_polling=False, poll_ms=200)
    await watcher.reconcile_all()
    entry = store.history("demo").entries[-1]
    assert entry.author == Author(kind="disk_edit", id="startup")
    assert store.history("demo").blobs.get(entry.files[-1].before) == b"one"
    await store.undo("demo", USER)
    assert (projects / "demo" / "files" / "a.md").read_text() == "one"


async def test_the_first_ever_scan_records_files_as_not_reversible(tmp_path: Path):
    projects = tmp_path / "projects"
    (projects / "old" / "files").mkdir(parents=True)
    (projects / "old" / "history").mkdir()
    (projects / "old" / "files" / "input.pdf").write_bytes(b"%PDF")
    (projects / "old" / "canvas.json").write_text('{"version": 1, "nodes": [], "edges": []}\n')
    store = ProjectStore(projects_root=projects)
    watcher = ProjectWatcher(store=store, projects_root=projects, live_run_for=lambda p, a: None, live_runs=lambda p: set(), live_turn_for=lambda p: None, force_polling=False, poll_ms=200)
    await watcher.reconcile_all()
    entries = store.history("old").entries
    assert entries and all(not e.reversible and e.reason.startswith("recorded by the first scan") for e in entries)
    assert store.history_status("old").undo is None


async def test_a_folder_that_arrives_or_leaves_whole_is_recorded_file_by_file(world, tmp_path: Path):
    # inotify reports a new folder before it can watch what was already
    # written inside it, and a folder moved away reports once.
    store, root, events, _, _, _, _ = world
    (root / "files" / "batch").mkdir()
    (root / "files" / "batch" / "a.txt").write_bytes(b"a")
    (root / "files" / "batch" / "b.txt").write_bytes(b"b")
    assert await wait_for(lambda: {"files/batch/a.txt", "files/batch/b.txt"} <= {
        p for e in store.history("demo").entries for p in e.paths})
    assert all(op.before is None for e in store.history("demo").entries if e.author.kind == "disk_edit" for op in e.files)
    (root / "files" / "batch").rename(tmp_path / "moved-out")
    assert await wait_for(lambda: {"files/batch/a.txt", "files/batch/b.txt"} <= {
        op.path for e in store.history("demo").entries for op in e.files if op.after is None})
    gone = store.history("demo").entries[-1]
    assert gone.reversible and all(op.captured for op in gone.files)
    await store.undo("demo", USER)
    assert (root / "files" / "batch" / "a.txt").read_bytes() == b"a"


@pytest.mark.parametrize(
    "folder",
    ["agents/x/workflow/30-empty", "agents/x/workflow/notes", "agents/copied"],
)
async def test_an_empty_folder_made_or_removed_outside_the_app_refreshes_the_canvas(world, folder):
    """A folder with no file is no edit, so no entry, but the view lists it:
    `stages_not_on_canvas`, `stages_error` or `agents_not_on_canvas`."""
    store, root, events, _, _, _, _ = world
    before = len(store.history("demo").entries)

    def refreshes() -> int:
        return sum(1 for i in events if i["command"] == "ReconcileDiskChange" and i["canvas_changed"])

    start = refreshes()
    (root / folder).mkdir()
    assert await wait_for(lambda: refreshes() > start)
    start = refreshes()
    (root / folder).rmdir()
    assert await wait_for(lambda: refreshes() > start)
    assert len(store.history("demo").entries) == before


async def test_reconciling_an_empty_folder_is_a_refresh_with_no_entry(world):
    store, root, events, _, _, _, _ = world
    (root / "agents/x/workflow/30-empty").mkdir()
    before = len(store.history("demo").entries)
    result = await store.apply(
        ReconcileDiskChange(project="demo", paths=["agents/x/workflow/30-empty"]), Author(kind="disk_edit", id="watcher")
    )
    assert result.canvas_changed and not result.noop and result.changed_paths == []
    assert len(store.history("demo").entries) == before


@pytest.mark.parametrize(
    "path",
    ["agents/x/workspace", "files/empty", "agents/x/workflow/10-a/scripts"],
)
async def test_another_empty_folder_stays_a_noop(world, path):
    """Only the folders that the view lists refresh it."""
    store, root, _, _, _, _, _ = world
    (root / path).mkdir(parents=True, exist_ok=True)
    result = await store.apply(
        ReconcileDiskChange(project="demo", paths=[path]), Author(kind="disk_edit", id="watcher")
    )
    assert result.noop or result.canvas_changed is False


async def test_a_folder_with_a_file_that_did_not_change_stays_a_noop(world):
    """Windows reports a folder as changed when a file in it changes: such
    an event must not send the whole view."""
    store, root, _, _, _, _, _ = world
    result = await store.apply(
        ReconcileDiskChange(project="demo", paths=["agents/x", "agents/x/workflow/10-a"]),
        Author(kind="disk_edit", id="watcher"),
    )
    assert result.noop


@pytest.mark.parametrize("path", ["agents/x/workflow/notes.txt", "agents/notes.txt"])
async def test_a_file_at_a_folder_path_that_did_not_change_stays_a_noop(world, path):
    """The echo of an app write: only a folder with no file sends the view."""
    store, *_ = world
    await store.apply(WriteFile(project="demo", path=path, text="note"), USER)
    result = await store.apply(
        ReconcileDiskChange(project="demo", paths=[path]), Author(kind="disk_edit", id="watcher")
    )
    assert result.noop


async def test_an_agent_folder_that_arrives_whole_is_recorded(world):
    store, root, events, _, _, _, _ = world
    (root / "agents" / "y").mkdir()
    (root / "agents" / "y" / "soul.md").write_bytes(b"# y\n")
    assert await wait_for(lambda: any("agents/y/soul.md" in e.paths for e in store.history("demo").entries))
    entry = store.history("demo").entries[-1]
    assert entry.author.kind == "disk_edit" and entry.files[-1].before is None


async def test_a_corrupt_mirror_makes_the_next_scan_a_first_scan(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    (projects / "demo" / "history" / "mirror.json").write_text("{broken", encoding="utf-8")
    store = ProjectStore(projects_root=projects)  # a fresh store re-reads the mirror
    watcher = ProjectWatcher(store=store, projects_root=projects, live_run_for=lambda p, a: None, live_runs=lambda p: set(), live_turn_for=lambda p: None, force_polling=False, poll_ms=200)
    await watcher.reconcile_all()
    entry = store.history("demo").entries[-1]
    assert entry.author.id == "startup" and not entry.reversible
    assert entry.reason.startswith("recorded by the first scan")
    assert (projects / "demo" / "history" / "mirror.json").read_text(encoding="utf-8").startswith("{")
    assert store.mirror("demo").state and not store.mirror("demo").unreadable


async def test_one_unnameable_path_does_not_silence_the_batch(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    (projects / "demo" / "files" / "ok.md").write_bytes(b"fine")
    (projects / "demo" / "files" / "CON.txt").write_bytes(b"windows says no")
    result = await store.apply(
        ReconcileDiskChange(project="demo", paths=["files/ok.md", "files/CON.txt", "files/a|b.md"]),
        Author(kind="disk_edit", id="watcher"),
    )
    assert result.changed_paths == ["files/ok.md"]
    assert store.history("demo").entries[-1].paths == ["files/ok.md"]
    # A folder holding the offender: the good files inside still get in.
    (projects / "demo" / "files" / "batch").mkdir()
    (projects / "demo" / "files" / "batch" / "good.md").write_bytes(b"g")
    (projects / "demo" / "files" / "batch" / "NUL.md").write_bytes(b"n")
    result = await store.apply(
        ReconcileDiskChange(project="demo", paths=["files/batch"]), Author(kind="disk_edit", id="watcher")
    )
    assert result.changed_paths == ["files/batch/good.md"]


async def test_a_junction_out_of_the_project_does_not_silence_the_batch_or_the_scan(tmp_path: Path):
    """Security M-4: the junction is refused (no blob of what is behind it,
    no entry) and the file beside it is still recorded; the startup scan
    does not report the junction again on every poll."""
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"not for the record")
    (projects / "demo" / "files" / "good.txt").write_bytes(b"fine")
    make_junction(projects / "demo" / "files" / "escape", outside)
    result = await store.apply(
        ReconcileDiskChange(project="demo", paths=["files"]), Author(kind="disk_edit", id="watcher")
    )
    assert result.changed_paths == ["files/good.txt"]
    assert [e.paths for e in store.history("demo").entries] == [["files/good.txt"]]
    assert not store.history("demo").blobs.has(sha(b"not for the record"))
    mirror = store.mirror("demo")
    assert not any(path.startswith("files/escape") for path in mirror.state)
    assert mirror.scan() == []
    # A second batch naming a file behind the junction: refused quietly, nothing recorded.
    again = await store.apply(
        ReconcileDiskChange(project="demo", paths=["files/escape/secret.txt"]),
        Author(kind="disk_edit", id="watcher"),
    )
    assert again.changed_paths == [] and len(store.history("demo").entries) == 1


async def test_a_mirrored_folder_replaced_by_an_escaping_junction_is_forgotten_not_re_reported(tmp_path: Path):
    """Final review, Minor 3, with a junction (it can stand only for a
    folder, so a mirrored folder is replaced): the scan sees the mirrored
    path gone, the reconcile refuses the junction and drops the mirror
    entry — so the next scan is quiet, instead of naming the path on every
    poll. No entry: the store never read what is behind the junction, so
    it has nothing honest to record."""
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(WriteFile(project="demo", path="files/d/a.md", text="mine"), USER)
    entries_before = len(store.history("demo").entries)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.md").write_bytes(b"not for the record")
    folder = projects / "demo" / "files" / "d"
    (folder / "a.md").unlink()
    folder.rmdir()
    make_junction(folder, outside)
    mirror = store.mirror("demo")
    assert mirror.scan() == ["files/d/a.md"]
    result = await store.apply(
        ReconcileDiskChange(project="demo", paths=["files/d/a.md"]), Author(kind="disk_edit", id="watcher")
    )
    assert result.noop
    assert "files/d/a.md" not in mirror.state
    assert mirror.scan() == []
    assert len(store.history("demo").entries) == entries_before
    assert not store.history("demo").blobs.has(sha(b"not for the record"))


async def test_an_external_edit_of_a_file_over_the_mirror_cap_is_not_reversible(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects, defaults=Defaults(history_mirror_cap_bytes=16))
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(WriteFile(project="demo", path="files/big.md", text="x" * 64), USER)
    (projects / "demo" / "files" / "big.md").write_text("y" * 64)
    await store.apply(
        ReconcileDiskChange(project="demo", paths=["files/big.md"]), Author(kind="disk_edit", id="watcher")
    )
    entry = store.history("demo").entries[-1]
    assert entry.command == "ReconcileDiskChange" and entry.files[-1].before is not None
    assert not entry.files[-1].captured and not entry.reversible
    assert "cap" in (entry.reason or "")
    assert store.history_status("demo").undo is not entry


async def test_a_mirrored_file_whose_copy_is_gone_says_so_not_the_cap(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    copy = store.mirror("demo").state["files/a.md"].sha
    (projects / "demo" / "history" / "blobs" / copy).unlink()  # the folder was copied without it
    (projects / "demo" / "files" / "a.md").write_text("edited")
    await store.apply(
        ReconcileDiskChange(project="demo", paths=["files/a.md"]), Author(kind="disk_edit", id="watcher")
    )
    entry = store.history("demo").entries[-1]
    assert not entry.reversible and not entry.files[-1].captured
    assert entry.reason == "files/a.md: its earlier content is not in the history"


async def test_a_run_folder_refresh_reaches_the_frame_but_not_the_entry(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    events: list[dict] = []

    async def on_change(project_id, info):
        events.append(info)

    store = ProjectStore(projects_root=projects, on_change=on_change)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    (projects / "demo" / "agents/x/runs/r1").mkdir(parents=True)
    (projects / "demo" / "agents/x/runs/r1/out.csv").write_bytes(b"x")
    (projects / "demo" / "files" / "a.md").write_bytes(b"a")
    result = await store.apply(
        ReconcileDiskChange(project="demo", paths=["agents/x/runs/r1/out.csv", "files/a.md"]),
        Author(kind="disk_edit", id="watcher"),
    )
    assert result.changed_paths == ["files/a.md"] and result.refreshed == ["agents/x/runs/r1/out.csv"]
    entry = store.history("demo").entries[-1]
    assert entry.paths == ["files/a.md"] and entry.summary == "changed on disk: files/a.md"
    assert events[-1]["changed_paths"] == ["files/a.md", "agents/x/runs/r1/out.csv"]
    assert events[-1]["canvas_changed"] is True


async def test_an_edit_in_the_assistant_folder_is_no_entry(world):
    store, root, events, _, _, _, _ = world
    before = len(store.history("demo").entries)
    (root / "assistant").mkdir(exist_ok=True)
    (root / "assistant" / "transcript.md").write_text("not a surface file", encoding="utf-8")
    await asyncio.sleep(1.0)
    assert len(store.history("demo").entries) == before


async def test_a_disk_edit_during_a_live_turn_is_the_turns(world):
    """copilot-local design §8.3: Copilot edits files with its own tools;
    during a live turn such an edit is the turn's, and undoable with it."""
    store, root, events, _, _, _, turns = world
    turns["demo"] = "20261027-100000"
    (root / "agents/x/soul.md").write_text("# x\n\nA new soul.\n", encoding="utf-8")
    assert await wait_for(lambda: any(e.paths == ["agents/x/soul.md"] for e in store.history("demo").entries))
    entry = store.history("demo").entries[-1]
    assert entry.author == Author(kind="assistant", id="20261027-100000")
    assert entry.reversible


async def test_a_workspace_edit_of_a_running_agent_during_a_turn_is_the_runs(world):
    """The rule is by place: the workspace of an agent with a live run is the
    run's, also while a turn is live."""
    store, root, events, live, _, _, turns = world
    turns["demo"] = "20261027-100000"
    live["x"] = "20261027-090000"
    (root / "agents/x/workspace/note.txt").write_text("from the turn", encoding="utf-8")
    assert await wait_for(lambda: any(e.paths == ["agents/x/workspace/note.txt"] for e in store.history("demo").entries))
    entry = store.history("demo").entries[-1]
    assert entry.author == Author(kind="agent_run", id="20261027-090000")


async def test_reconcile_project_records_what_the_watcher_did_not_see(tmp_path: Path):
    """The end of a turn: every surface file that differs from the mirror is
    recorded now, with the turn's author, also with no watcher running."""
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    turns = {"demo": "20261027-100000"}
    watcher = ProjectWatcher(
        store=store,
        projects_root=projects,
        live_run_for=lambda p, a: None,
        live_runs=lambda p: set(),
        live_turn_for=lambda p: turns.get(p),
        force_polling=False,
        poll_ms=200,
    )
    root = projects / "demo"
    (root / "agents/x/soul.md").write_text("# x\n\nWritten by Copilot.\n", encoding="utf-8")
    (root / "files").mkdir(exist_ok=True)
    (root / "files/new.md").write_text("new", encoding="utf-8")
    await watcher.reconcile_project("demo")
    entry = store.history("demo").entries[-1]
    assert entry.author == Author(kind="assistant", id="20261027-100000")
    assert sorted(entry.paths) == ["agents/x/soul.md", "files/new.md"]
    # A second call finds nothing new.
    await watcher.reconcile_project("demo")
    assert store.history("demo").entries[-1].id == entry.id


