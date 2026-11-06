"""BUG-049: an internal log or record update keeps no before-content. Each
streamed event of a turn copied the whole assistant.log into history/blobs/,
and no entry ever cited the copy. The update itself stays: the records keep
their contents, and ordinary edits keep undo and redo. The history/blobs/
folder on disk is what these tests read."""

import asyncio
from pathlib import Path

import pytest
from watchfiles import Change

from tests.copilot_helpers import call_server, final, queue_runs, say, use_fake_copilot, write
from tests.junctions import make_junction
from tests.local_runs import assistant_service
from wocai.copilot.tokens import TokenRegistry
from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import (
    AppendAssistantLog,
    AppendFile,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    ReconcileDiskChange,
    RecordAssistantTurn,
    WriteFile,
    WriteRunState,
    WriteTurnPrompt,
)
from wocai.store.config import ConfigStore
from wocai.store.history import sha256
from wocai.store.paths import PathError
from wocai.store.runstate import RunState
from wocai.store.store import ProjectStore
from wocai.store.transcript import TurnRecord
from wocai.store.watcher import ProjectWatcher

USER = Author()
TURN = Author(kind="assistant", id="20261106-100000")
EDIT = Author(kind="disk_edit", id="watcher")
RUN = Author(kind="agent_run", id="r1")
AUTHORS = {"user": USER, "assistant": TURN, "disk_edit": EDIT, "agent_run": RUN}

STATE = RunState(run_id="r1", project="demo", agent="x", kind="agent", created_at="2026-11-06T10:00:00Z")
RECORD = TurnRecord(
    turn_id="t1",
    project="demo",
    status="finished",
    created_at="2026-11-06T10:00:00Z",
    requested_by=USER,
    user_text="hi",
)

LINE = "one line\n"
RUN_FILE = "agents/x/runs/r1"
ASSISTANT_LOG = "assistant/assistant.log"
TRANSCRIPT = "assistant/transcript.jsonl"

STATE_TEXT = STATE.model_dump_json(indent=2) + "\n"
RECORD_LINE = RECORD.model_dump_json() + "\n"

# Each internal update class: the command, the file it writes, and what the
# file holds after the command ran three times.
UPDATES = {
    "assistant_log": (AppendAssistantLog(project="demo", text=LINE), ASSISTANT_LOG, LINE * 3),
    "turn_record": (RecordAssistantTurn(project="demo", record=RECORD), TRANSCRIPT, RECORD_LINE * 3),
    "turn_prompt": (
        WriteTurnPrompt(project="demo", turn_id="t1", text=LINE),
        "assistant/turns/t1.md",
        LINE,
    ),
    "run_state": (
        WriteRunState(project="demo", agent="x", run_id="r1", state=STATE),
        f"{RUN_FILE}/run.json",
        STATE_TEXT,
    ),
    "run_log": (AppendFile(project="demo", path=f"{RUN_FILE}/run.log", text=LINE), f"{RUN_FILE}/run.log", LINE * 3),
    "run_report": (
        AppendFile(project="demo", path=f"{RUN_FILE}/run-report.md", text=LINE),
        f"{RUN_FILE}/run-report.md",
        LINE * 3,
    ),
}


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    projects = tmp_path / "projects"
    projects.mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    return store


def blobs(store: ProjectStore) -> set[str]:
    return {p.name for p in (store.project_root("demo") / "history" / "blobs").iterdir()}


def entry_count(store: ProjectStore) -> int:
    return len(store.history("demo").entries)


@pytest.mark.parametrize("author", AUTHORS.values(), ids=AUTHORS.keys())
@pytest.mark.parametrize("update", UPDATES.values(), ids=UPDATES.keys())
async def test_an_internal_update_stores_no_copy_and_keeps_its_content(store, update, author):
    cmd, path, content = update
    kept = blobs(store)
    entries = entry_count(store)
    for _ in range(3):
        await store.apply(cmd, author)
    assert blobs(store) == kept
    assert entry_count(store) == entries
    assert (store.project_root("demo") / path).read_bytes() == content.encode("utf-8")


async def test_the_markdown_transcript_stores_no_copy_and_keeps_each_section(store):
    kept = blobs(store)
    for _ in range(2):
        await store.apply(RecordAssistantTurn(project="demo", record=RECORD), TURN)
    assert blobs(store) == kept
    text = (store.project_root("demo") / "assistant" / "transcript.md").read_text("utf-8")
    assert text.count("hi") == 2


async def test_a_trail_command_that_fails_halfway_stores_no_copy(store):
    """The transcript's Markdown is appended first; the JSONL write then
    fails. A trail command gets no entry on this path either, so a copy of
    the Markdown would have no entry to cite it."""
    await store.apply(RecordAssistantTurn(project="demo", record=RECORD), TURN)
    root = store.project_root("demo")
    jsonl = root / TRANSCRIPT
    jsonl.unlink()
    jsonl.mkdir()
    kept = blobs(store)
    entries = entry_count(store)
    with pytest.raises(PathError):
        await store.apply(RecordAssistantTurn(project="demo", record=RECORD), TURN)
    assert blobs(store) == kept
    assert entry_count(store) == entries


async def test_a_link_on_the_path_of_an_internal_log_is_refused_with_no_copy(store, tmp_path):
    """A junction at the folder of the log: the path check refuses it."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "assistant.log").write_bytes(b"not the project's")
    root = store.project_root("demo")
    make_junction(root / "assistant", outside)
    kept = blobs(store)
    with pytest.raises(PathError):
        await store.apply(AppendAssistantLog(project="demo", text=LINE), TURN)
    assert blobs(store) == kept
    assert (outside / "assistant.log").read_bytes() == b"not the project's"


@pytest.mark.parametrize(
    "target, refusal",
    [("files/target", "symbolic link"), ("../outside", "resolves outside the project")],
    ids=["inside the project", "outside the project"],
)
async def test_a_link_at_an_internal_log_is_refused_with_no_copy(store, target, refusal):
    """A junction at the file name (a symbolic link needs a privilege that a
    test account can lack). A trail update no longer reads the old bytes, so
    the name check refuses a target outside the project, and for a target
    inside it the write itself is the check that refuses the link."""
    root = store.project_root("demo")
    folder = (root / target).resolve()
    folder.mkdir(parents=True)
    (folder / "kept.txt").write_bytes(b"not a log")
    (root / ASSISTANT_LOG).parent.mkdir(exist_ok=True)
    make_junction(root / ASSISTANT_LOG, folder)
    kept = blobs(store)
    with pytest.raises(PathError, match=refusal):
        await store.apply(AppendAssistantLog(project="demo", text=LINE), TURN)
    assert blobs(store) == kept
    assert [file.name for file in folder.iterdir()] == ["kept.txt"]
    assert (folder / "kept.txt").read_bytes() == b"not a log"


@pytest.mark.parametrize("author", [USER, TURN], ids=["user", "assistant"])
@pytest.mark.parametrize(
    "path",
    ["files/run.log", "files/assistant.log", "agents/x/workspace/run-report.md"],
)
async def test_a_file_with_an_internal_name_elsewhere_keeps_undo_and_redo(store, path, author):
    """The name alone is not enough: only a file of a run is a trail file."""
    await store.apply(WriteFile(project="demo", path=path, text="old\n"), USER)
    await store.apply(AppendFile(project="demo", path=path, text="new\n"), author)
    entry = store.history("demo").entries[-1]
    assert entry.command == "AppendFile" and entry.reversible
    assert sha256(b"old\n") in blobs(store)
    file = store.project_root("demo") / path
    await store.undo("demo", USER)
    assert file.read_bytes() == b"old\n"
    await store.redo("demo", USER)
    assert file.read_bytes() == b"old\nnew\n"


async def test_a_user_write_into_a_run_folder_keeps_its_before_content(store):
    """WriteFile is not a trail command: a person's save of a run file is
    an edit like any other, also with a trail file's name."""
    path = f"{RUN_FILE}/run.log"
    await store.apply(AppendFile(project="demo", path=path, text=LINE), RUN)
    await store.apply(WriteFile(project="demo", path=path, text="edited\n"), USER)
    entry = store.history("demo").entries[-1]
    assert entry.command == "WriteFile" and entry.reversible
    assert sha256(LINE.encode()) in blobs(store)


@pytest.fixture
def watcher(store: ProjectStore) -> ProjectWatcher:
    return ProjectWatcher(
        store=store,
        projects_root=store.projects_root,
        live_run_for=lambda project, agent: None,
        live_runs=lambda project: set(),
        live_turn_for=lambda project: TURN.id,
        force_polling=False,
        poll_ms=200,
    )


@pytest.mark.parametrize("path", [ASSISTANT_LOG, TRANSCRIPT, f"{RUN_FILE}/run.log", f"{RUN_FILE}/run.json"])
@pytest.mark.parametrize("change", [Change.added, Change.modified], ids=["added", "modified"])
async def test_the_watcher_makes_no_copy_of_an_internal_log(store, watcher, path, change):
    """The mirror's copies are the other route into history/blobs/. An
    internal file is not on its surface, in a live turn too, and the scan
    of a turn does not report it."""
    root = store.project_root("demo")
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"first\n")
    kept = blobs(store)
    entries = entry_count(store)
    for text in (b"first\nsecond\n", b"first\nsecond\nthird\n"):
        file.write_bytes(text)
        await watcher._handle({(change, str(file))})
        await watcher.reconcile_project("demo")
    assert blobs(store) == kept
    assert entry_count(store) == entries
    assert path not in store.mirror("demo").state


@pytest.mark.parametrize("path", [ASSISTANT_LOG, f"{RUN_FILE}/run.log"])
async def test_a_reconcile_that_names_an_internal_log_makes_no_copy(store, path):
    """Past the watcher's filter, the handler's surface check holds."""
    file = store.project_root("demo") / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"changed\n")
    kept = blobs(store)
    entries = entry_count(store)
    await store.apply(ReconcileDiskChange(project="demo", paths=[path]), TURN)
    assert blobs(store) == kept
    assert entry_count(store) == entries


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    config = ConfigStore(config_root=tmp_path / "config")
    script = use_fake_copilot(monkeypatch, tmp_path)
    tokens = TokenRegistry()
    with call_server(tokens, asyncio.get_running_loop()) as url:
        yield store, assistant_service(store=store, config=config, tokens=tokens, base_url=url), script


async def run_turn(service) -> str:
    view = await service.start("demo", "go", USER)
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)
    return view.turn_id


async def test_a_turn_that_streams_events_stores_no_copy_of_its_log(world):
    store, service, script = world
    kept = blobs(store)
    queue_runs(script, [[*(say(f"step {n}") for n in range(20)), final("Done.")] for _ in range(2)])
    await run_turn(service)
    await run_turn(service)
    assert blobs(store) == kept
    root = store.project_root("demo")
    log = (root / ASSISTANT_LOG).read_text("utf-8")
    assert log.count("step 19") == 2
    assert len((root / TRANSCRIPT).read_text("utf-8").splitlines()) == 4


async def test_undo_this_turn_and_redo_keep_the_turn_edit_and_leave_the_records(world):
    store, service, script = world
    await store.apply(WriteFile(project="demo", path="files/notes.md", text="before\n"), USER)
    root = store.project_root("demo")
    queue_runs(script, [[say("editing"), write("files/notes.md", "after\n"), final("Done.")]])
    turn_id = await run_turn(service)
    note = root / "files" / "notes.md"
    assert note.read_text("utf-8") == "after\n"
    assert sha256(b"before\n") in blobs(store)
    records = {p: (root / p).read_bytes() for p in (ASSISTANT_LOG, TRANSCRIPT, f"assistant/turns/{turn_id}.md")}
    await store.undo_turn("demo", USER, turn_id=turn_id)
    assert note.read_text("utf-8") == "before\n"
    await store.redo("demo", USER)
    assert note.read_text("utf-8") == "after\n"
    assert {p: (root / p).read_bytes() for p in records} == records
