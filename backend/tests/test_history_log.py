import json
from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    AppendFile,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    CreateStage,
    DeleteFile,
    RecordAssistantTurn,
    RemoveNode,
    WriteFile,
    WriteRunState,
)
from wocai.store.history import MAX_LOG_LINE, HistoryEntry, LogFile, derive
from wocai.store.runstate import RunState
from wocai.store.store import ProjectStore
from wocai.store.transcript import TurnRecord

USER = Author()
RUN = Author(kind="agent_run", id="20260916-100000")
TURN = Author(kind="assistant", id="20260916-110000")


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


def entries(store: ProjectStore) -> list[HistoryEntry]:
    return store.history("demo").entries


async def test_a_user_write_is_an_entry_with_before_content(store):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    first, second = entries(store)
    assert (first.seq, second.seq) == (1, 2)
    assert first.command == "WriteFile" and first.summary == "wrote files/a.md"
    assert first.files[-1].before is None and first.reversible
    assert second.files[-1].captured and second.reversible
    assert store.history("demo").blobs.get(second.files[-1].before) == b"one"
    assert second.author == USER and second.at.endswith("Z")


async def test_the_log_is_on_disk_one_line_per_entry_and_survives_a_new_store(store, tmp_path):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    log = tmp_path / "projects" / "demo" / "history" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["command"] == "WriteFile"
    fresh = ProjectStore(projects_root=tmp_path / "projects")
    assert [e.id for e in fresh.history("demo").entries] == [e.id for e in entries(store)]


async def test_the_line_bound_applies_to_the_content_not_the_newline(store, tmp_path):
    """A line of exactly MAX_LOG_LINE bytes plus its newline is an entry;
    one byte more of content is skipped, and the entry after it still
    reads."""
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    log = tmp_path / "projects" / "demo" / "history" / "log.jsonl"
    line = json.loads(log.read_text(encoding="utf-8"))
    padded = dict(line, seq=2, id="e2")
    padded["summary"] = "x" * (MAX_LOG_LINE - len(json.dumps(dict(padded, summary=""))))
    exact = json.dumps(padded)
    assert len(exact) == MAX_LOG_LINE
    over = json.dumps(dict(padded, seq=3, id="e3", summary=padded["summary"] + "y"))
    last = json.dumps(dict(line, seq=4, id="e4"))
    # newline="\n": the app writes the log with LF; Windows text mode would add a CR.
    log.write_text(
        log.read_text(encoding="utf-8") + exact + "\n" + over + "\n" + last + "\n",
        encoding="utf-8",
        newline="\n",
    )
    assert [e.seq for e in LogFile(tmp_path / "projects" / "demo").read()] == [1, 2, 4]


async def test_a_run_write_is_recorded_but_not_captured_and_not_reversible(store):
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    await store.apply(WriteFile(project="demo", path="agents/x/runs/r1/out.csv", text="a"), RUN)
    folder, write = entries(store)[-2:]
    assert folder.command == "CreateRunFolder" and not folder.reversible
    assert write.author == RUN and not write.reversible and "run" in write.reason
    assert write.files[-1].before is None and not write.files[-1].captured


async def test_trail_files_are_not_entries(store):
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    before = len(entries(store))
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    state = RunState(run_id="r1", project="demo", agent="x", kind="agent", created_at="2026-09-16T10:00:00Z")
    await store.apply(WriteRunState(project="demo", agent="x", run_id="r1", state=state), RUN)
    await store.apply(AppendFile(project="demo", path="agents/x/runs/r1/run.log", text="l\n"), RUN)
    await store.apply(AppendFile(project="demo", path="agents/x/runs/r1/run-report.md", text="# r\n"), RUN)
    record = TurnRecord(turn_id="t1", project="demo", status="finished", created_at="2026-09-16T11:00:00Z", requested_by=USER, user_text="hi")
    await store.apply(RecordAssistantTurn(project="demo", record=record), TURN)
    assert [e.command for e in entries(store)[before:]] == ["CreateRunFolder"]


async def test_an_ordinary_append_is_an_entry(store):
    await store.apply(AppendFile(project="demo", path="files/notes.md", text="a\n"), USER)
    assert entries(store)[-1].command == "AppendFile" and entries(store)[-1].reversible


async def test_canvas_changes_are_captured_by_diff(store):
    result = await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    entry = entries(store)[-1]
    assert [op.kind for op in entry.canvas] == ["node"]
    assert all(op.before is None for op in entry.canvas)
    assert {op.after["type"] for op in entry.canvas} == {"agent"}
    dir_ops = [op for op in entry.files if op.op == "dir"]
    assert {op.path for op in dir_ops} >= {"agents/x", "agents/x/workflow", "agents/x/workspace", "agents/x/runs"}
    await store.apply(RemoveNode(project="demo", node=result.node_id), USER)
    removed = entries(store)[-1]
    assert all(op.after is None for op in removed.canvas) and removed.files == []


async def test_a_file_over_the_cap_makes_the_entry_not_reversible(store, monkeypatch):
    big = "x" * 20
    monkeypatch.setattr(store, "_history_blob_cap", lambda: 10)
    await store.apply(WriteFile(project="demo", path="files/big.txt", text=big), USER)
    await store.apply(DeleteFile(project="demo", path="files/big.txt"), USER)
    entry = entries(store)[-1]
    assert not entry.reversible and "files/big.txt" in entry.reason


async def test_the_delete_of_a_created_agent_records_every_file_it_removes(store):
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    node = next(n.id for n in read_canvas(store.project_root("demo")).nodes if n.path == "agents/x")
    await store.apply(RemoveNode(project="demo", node=node, delete_backing=True), USER)
    entry = entries(store)[-1]
    writes = {op.path for op in entry.files if op.op == "write"}
    assert writes >= {"agents/x/soul.md", "agents/x/agent.json", "agents/x/workflow/10-extract/rules.md"}
    assert all(op.captured for op in entry.files if op.op == "write")
    assert entry.reversible


async def test_history_status_is_the_derived_cursor(store):
    assert store.history_status("demo").undo is None
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    assert store.history_status("demo").undo.command == "WriteFile"
    assert store.history_status("demo").redo is None


async def test_notify_carries_the_entry(store, tmp_path):
    seen = []

    async def on_change(project_id, info):
        seen.append(info)

    store.on_change = on_change
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    assert seen[-1]["entry"]["command"] == "WriteFile"
    assert seen[-1]["cursor"]["undo"]["id"] == seen[-1]["entry"]["id"]
    # BUG-018: the frame carries the panel's view, not the engine's hashes.
    assert seen[-1]["entry"]["state"] == "live"
    assert "before" not in seen[-1]["entry"]["files"][0]


def test_a_bad_log_line_is_skipped_not_repaired(tmp_path):
    root = tmp_path / "demo"
    (root / "history").mkdir(parents=True)
    good = HistoryEntry(id="h_1", seq=1, at="2026-09-16T10:00:00Z", author=USER, command="WriteFile", summary="wrote a")
    (root / "history" / "log.jsonl").write_text(good.model_dump_json() + "\n{not json\n", encoding="utf-8")
    assert [e.id for e in LogFile(root).read()] == ["h_1"]


def test_derive_walks_undo_and_redo():
    def e(id, undo_of=(), kind="user", reversible=True):
        return HistoryEntry(id=id, seq=int(id[1:]), at="t", author=Author(kind=kind, id="x"), command="WriteFile", summary="", reversible=reversible, undo_of=list(undo_of))

    log = [e("h1"), e("h2")]
    assert derive(log).undo.id == "h2" and derive(log).redo is None
    log.append(e("h3", undo_of=["h2"]))
    c = derive(log)
    assert c.undo.id == "h1" and c.redo.id == "h3"
    log.append(e("h4", undo_of=["h3"]))          # redo
    c = derive(log)
    assert c.undo.id == "h2" and c.redo is None
    log.append(e("h5", undo_of=["h2"]))          # undo again
    log.append(e("h6", kind="agent_run", reversible=False))   # a run does not invalidate redo
    assert derive(log).redo.id == "h5"
    log.append(e("h7"))                          # a user mutation does
    assert derive(log).redo is None and derive(log).undo.id == "h7"


async def test_a_trail_append_is_one_inside_a_run_folder_not_any_file_with_that_name(store):
    await store.apply(AppendFile(project="demo", path="files/run.log", text="x"), USER)
    entry = entries(store)[-1]
    assert entry.command == "AppendFile" and entry.paths == ["files/run.log"] and entry.reversible
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(AppendFile(project="demo", path="agents/x/workspace/run-report.md", text="y"), USER)
    assert entries(store)[-1].paths == ["agents/x/workspace/run-report.md"]
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    count = len(entries(store))
    await store.apply(AppendFile(project="demo", path="agents/x/runs/r1/run.log", text="z"), RUN)
    assert len(entries(store)) == count


def test_a_settings_summary_names_each_setting_once():
    from wocai.store.commands import UpdateAgentSettings
    from wocai.store.history import describe

    def summary(**fields) -> str:
        return describe("UpdateAgentSettings", UpdateAgentSettings(project="demo", agent="x", **fields), None)

    assert summary(append_output=None, outputs=[]) == "changed x's output template"
    assert summary(append_output={"name": "a.md"}) == "changed x's output template"
    assert summary(model="m", outputs=[]) == "changed x's model and output template"
    assert summary(model="m", time_limit_minutes=5, outputs=[]) == (
        "changed x's model and output template and time limit"
    )
    assert summary() == "changed x's settings"
