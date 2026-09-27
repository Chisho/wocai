import hashlib
import json
from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.canvas import Position, output_id, read_canvas
from wocai.store.history import FileOp, HistoryEntry, undone_ids
from wocai.store.revert import dry_run
from wocai.store.commands import (
    Connect,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    CreateStage,
    ImportedFile,
    ImportFiles,
    MoveNode,
    ReconcileDiskChange,
    RemoveNode,
    RenameAgent,
    ReorderStages,
    UpdateAgentSettings,
    WriteFile,
    WriteRunState,
)
from wocai.store.runstate import RunState
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
RUN = Author(kind="agent_run", id="20260916-100000")
DISK = Author(kind="disk_edit", id="watcher")


def tree(root: Path) -> dict[str, str]:
    """Every file (by sha) and folder outside history/ and assistant/ — the
    whole project state, so a leftover empty folder fails an equality too."""
    out = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel.startswith("history") or rel.startswith("assistant"):
            continue
        if p.is_file():
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        elif p.is_dir():
            out[rel + "/"] = "dir"
    return out


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


async def make_agent(store, name="x"):
    result = await store.apply(CreateAgent(project="demo", name=name, position=Position(x=0, y=0)), USER)
    return result.node_id


async def test_undo_and_redo_a_write(store):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    root = store.project_root("demo")
    entry, view = await store.undo("demo", USER)
    assert entry.command == "Revert" and len(entry.undo_of) == 1
    assert (root / "files" / "a.md").read_text() == "one"
    assert store.history_status("demo").redo.id == entry.id
    await store.undo("demo", USER)
    assert not (root / "files" / "a.md").exists()
    await store.redo("demo", USER)
    assert (root / "files" / "a.md").read_text() == "one"
    await store.redo("demo", USER)
    assert (root / "files" / "a.md").read_text() == "two"
    assert store.history_status("demo").redo is None


async def test_nothing_to_undo_or_redo_are_refusals(store):
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "nothing_to_undo"
    with pytest.raises(PathError) as exc:
        await store.redo("demo", USER)
    assert exc.value.code == "nothing_to_redo"


async def test_undo_of_create_agent_restores_the_tree_byte_for_byte(store):
    root = store.project_root("demo")
    before = tree(root)
    canvas_before = (root / "canvas.json").read_bytes()
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    await store.undo("demo", USER)
    await store.undo("demo", USER)
    assert tree(root) == before
    assert (root / "canvas.json").read_bytes() == canvas_before
    assert not (root / "agents" / "x").exists()


async def test_redo_of_a_stage_brings_folder_and_node_back(store):
    root = store.project_root("demo")
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    after = tree(root)
    await store.undo("demo", USER)
    await store.redo("demo", USER)
    assert tree(root) == after
    assert (root / "agents/x/workflow/10-extract/rules.md").is_file()
    assert any(n.type == "stage" for n in read_canvas(root).nodes)


async def test_reorder_and_rename_round_trip(store):
    root = store.project_root("demo")
    await make_agent(store)
    for name in ("a", "b", "c"):
        await store.apply(CreateStage(project="demo", agent="x", name=name), USER)
    await store.apply(ReorderStages(project="demo", agent="x", order=["30-c", "10-a", "20-b"]), USER)
    assert store.stage_folders("demo", "x") == ["10-c", "20-a", "30-b"]
    await store.undo("demo", USER)
    assert store.stage_folders("demo", "x") == ["10-a", "20-b", "30-c"]
    await store.apply(RenameAgent(project="demo", agent="x", name="y"), USER)
    assert (root / "agents" / "y").is_dir()
    await store.undo("demo", USER)
    assert (root / "agents" / "x").is_dir() and not (root / "agents" / "y").exists()
    assert all(n.path.startswith("agents/x") for n in read_canvas(root).nodes)


async def test_undo_of_delete_backing_restores_every_file_and_node(store):
    root = store.project_root("demo")
    agent = await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    await store.apply(WriteFile(project="demo", path="agents/x/soul.md", text="# x\nreal soul\n"), USER)
    before = tree(root)
    nodes_before = {n.id for n in read_canvas(root).nodes}
    await store.apply(RemoveNode(project="demo", node=agent, delete_backing=True), USER)
    assert not (root / "agents" / "x").exists()
    await store.undo("demo", USER)
    assert tree(root) == before
    assert {n.id for n in read_canvas(root).nodes} == nodes_before


async def test_undo_of_create_agent_is_refused_while_it_has_runs(store):
    await make_agent(store)
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "history_conflict"
    assert "agents/x/runs" in exc.value.detail and "r1" in exc.value.detail


async def test_a_run_write_after_a_user_write_is_a_conflict_unless_forced(store):
    root = store.project_root("demo")
    await make_agent(store)
    await store.apply(WriteFile(project="demo", path="agents/x/workspace/n.md", text="mine"), USER)
    await store.apply(WriteFile(project="demo", path="agents/x/workspace/n.md", text="the run's"), RUN)
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "history_conflict" and "20260916-100000" in exc.value.detail
    assert (root / "agents/x/workspace/n.md").read_text() == "the run's"
    entry, _ = await store.undo("demo", USER, force=True)
    assert entry.skipped == ["agents/x/workspace/n.md"]
    assert (root / "agents/x/workspace/n.md").read_text() == "the run's"


async def test_a_conflict_names_the_unrecorded_disk_change_not_the_last_logged_toucher(store):
    """The change that makes an undo conflict may not be in the log at all —
    a hand edit the watcher has not recorded yet. Naming the newest logged
    entry then (an earlier undo that put the file back, say) is a lie."""
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    await store.undo("demo", USER)  # a.md is "one" again; the Revert is the newest toucher
    (root / "files" / "a.md").unlink()  # edited on disk, nothing recorded
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "history_conflict"
    assert "not recorded yet" in exc.value.detail and "undid" not in exc.value.detail


async def test_undoing_a_template_removal_restores_the_entry_and_its_chain_edge(store):
    """SPEC §7 item 7: one entry holds the agent.json edit and the chain
    edge it removed; one undo puts both back, one redo takes both again."""
    root = store.project_root("demo")
    agent = await make_agent(store)
    other = await store.apply(CreateAgent(project="demo", name="y", position=Position(x=400, y=0)), USER)
    await store.apply(UpdateAgentSettings(project="demo", agent="x", outputs=[{"name": "report.md"}]), USER)
    source = output_id(agent, "report.md")
    await store.apply(Connect(project="demo", source=source, target=other.node_id, type="chain"), USER)
    template_before = (root / "agents/x/agent.json").read_bytes()
    await store.apply(UpdateAgentSettings(project="demo", agent="x", outputs=[]), USER)
    assert read_canvas(root).edges == []
    await store.undo("demo", USER)
    assert (root / "agents/x/agent.json").read_bytes() == template_before
    assert [(e.source, e.target) for e in read_canvas(root).edges] == [(source, other.node_id)]
    assert [e.status for e in store.get_project("demo").canvas.edges] == ["ok"]
    await store.redo("demo", USER)
    assert read_canvas(root).edges == []


async def test_a_run_ending_changes_what_an_output_shows_and_leaves_nothing_to_undo(store):
    """Runs never write the canvas: the Output resolves through run.json,
    which is the run's record, not an entry."""
    root = store.project_root("demo")
    await make_agent(store)
    await store.apply(UpdateAgentSettings(project="demo", agent="x", outputs=[{"name": "report.md"}]), USER)
    canvas_before = (root / "canvas.json").read_bytes()
    cursor_before = store.history_status("demo").undo
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="r1"), RUN)
    await store.apply(WriteFile(project="demo", path="agents/x/runs/r1/report.md", text="r"), RUN)
    state = RunState(run_id="r1", project="demo", agent="x", kind="agent", status="finished", created_at="t")
    await store.apply(WriteRunState(project="demo", agent="x", run_id="r1", state=state), RUN)
    assert (root / "canvas.json").read_bytes() == canvas_before
    view = next(n for n in store.get_project("demo").canvas.nodes if n.type == "output")
    assert view.resolved_path == "agents/x/runs/r1/report.md"
    assert store.history_status("demo").undo == cursor_before


async def test_import_and_move_and_connect_round_trip(store):
    root = store.project_root("demo")
    agent = await make_agent(store)
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(name="in.pdf", content=b"%PDF\x00\x01")], position=Position(x=0, y=0)),
        USER,
    )
    input_id = next(n.id for n in read_canvas(root).nodes if n.type == "input")
    await store.apply(MoveNode(project="demo", node=agent, position=Position(x=9, y=9)), USER)
    await store.apply(Connect(project="demo", source=input_id, target=agent, type="data_in"), USER)
    assert len(read_canvas(root).edges) == 1
    await store.undo("demo", USER)
    assert read_canvas(root).edges == []
    await store.undo("demo", USER)
    assert read_canvas(root).node(agent).position == Position(x=0, y=0)
    await store.undo("demo", USER)
    assert not (root / "files/in.pdf").exists()
    await store.redo("demo", USER)
    assert (root / "files/in.pdf").read_bytes() == b"%PDF\x00\x01"


async def test_expect_guards_a_stale_button(store):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER, expect="h_nope")
    assert exc.value.code == "history_out_of_date"


async def test_the_index_is_rebuilt_from_disk_after_a_restart(store, tmp_path):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.undo("demo", USER)
    fresh = ProjectStore(projects_root=tmp_path / "projects")
    cursor = fresh.history_status("demo")
    assert cursor.undo is None and cursor.redo is not None
    await fresh.redo("demo", USER)
    assert (fresh.project_root("demo") / "files/a.md").read_text() == "one"


async def test_undo_range_reverts_everything_back_to_an_entry(store):
    root = store.project_root("demo")
    before = tree(root)
    await make_agent(store)
    first = store.history("demo").entries[-1]
    await store.apply(CreateStage(project="demo", agent="x", name="a"), USER)
    await store.apply(WriteFile(project="demo", path="files/later.md", text="user edit after"), USER)
    entry, _ = await store.undo_range("demo", USER, from_entry_id=first.id)
    assert len(entry.undo_of) == 3
    assert tree(root) == before


async def test_undo_range_over_a_create_then_edit_of_one_file_is_clean(store):
    root = store.project_root("demo")
    before = tree(root)
    await make_agent(store)
    first = store.history("demo").entries[-1]
    await store.apply(WriteFile(project="demo", path="agents/x/soul.md", text="# x\nedited\n"), USER)
    entry, _ = await store.undo_range("demo", USER, from_entry_id=first.id)
    assert entry.skipped == []
    assert tree(root) == before


async def test_undo_range_over_a_stage_and_an_edit_of_its_rules_is_clean(store):
    root = store.project_root("demo")
    before = tree(root)
    await make_agent(store)
    first = store.history("demo").entries[-1]
    await store.apply(CreateStage(project="demo", agent="x", name="extract"), USER)
    await store.apply(
        WriteFile(project="demo", path="agents/x/workflow/10-extract/rules.md", text="# rules\n"), USER
    )
    entry, _ = await store.undo_range("demo", USER, from_entry_id=first.id)
    assert entry.skipped == []
    assert tree(root) == before


async def test_a_missing_blob_refuses_before_anything_is_applied(store):
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    blob = store.history("demo").entries[-1].files[0].before
    (root / "history" / "blobs" / blob).unlink()
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "history_unavailable"
    assert (root / "files" / "a.md").read_text() == "two"
    assert store.history("demo").entries[-1].command == "WriteFile"


async def test_a_forced_undo_reports_the_folders_it_had_to_leave(store):
    root = store.project_root("demo")
    await make_agent(store)
    await store.apply(WriteFile(project="demo", path="agents/x/workspace/n.md", text="mine"), RUN)
    entry, _ = await store.undo("demo", USER, force=True)
    assert "agents/x/workspace" in entry.skipped and "agents/x" in entry.skipped
    assert (root / "agents/x/workspace/n.md").is_file()
    assert not (root / "agents/x/soul.md").exists()
    assert entry.paths == ["agents/x/agent.json", "agents/x/soul.md"]


async def test_undo_of_a_hand_edited_canvas_restores_the_graph_and_redo_brings_the_edit_back(store):
    """canvas.json is written by `apply` from the in-memory canvas after the
    handler returns, so a byte write of the blob would be overwritten and the
    undo would be a no-op with a false entry. The graph itself is restored."""
    root = store.project_root("demo")
    agent = await make_agent(store)
    canvas_file = root / "canvas.json"
    edited = read_canvas(root)
    edited.node(agent).position = Position(x=500, y=500)
    canvas_file.write_text(edited.model_dump_json(indent=2, exclude_none=True), encoding="utf-8")
    await store.apply(ReconcileDiskChange(project="demo", paths=["canvas.json"]), DISK)
    assert store.history("demo").entries[-1].reversible
    entry, view = await store.undo("demo", USER)
    assert read_canvas(root).node(agent).position == Position(x=0, y=0)
    assert view.canvas.nodes[0].position == Position(x=0, y=0)
    (op,) = entry.canvas
    assert op.id == agent and op.before["position"] == {"x": 500.0, "y": 500.0}
    assert op.after["position"] == {"x": 0.0, "y": 0.0}
    await store.redo("demo", USER)
    assert read_canvas(root).node(agent).position == Position(x=500, y=500)


async def test_a_hand_edit_of_canvas_json_can_be_undone_after_a_later_canvas_command(store):
    """BUG-022: a later write_canvas re-serializes the file, so the bytes
    differ from the entry's after-sha; the entry carries node-level canvas
    ops and is reverted through them, like any canvas command."""
    root = store.project_root("demo")
    a = await make_agent(store, "a")
    b = await make_agent(store, "b")
    edited = read_canvas(root)
    edited.node(a).position = Position(x=500, y=500)
    (root / "canvas.json").write_text(edited.model_dump_json(indent=2, exclude_none=True), encoding="utf-8")
    await store.apply(ReconcileDiskChange(project="demo", paths=["canvas.json"]), DISK)
    disk_edit = store.history("demo").entries[-1]
    assert [op.id for op in disk_edit.canvas] == [a]
    await store.apply(MoveNode(project="demo", node=b, position=Position(x=9, y=9)), USER)
    await store.undo("demo", USER)  # the move
    await store.undo("demo", USER)  # the hand edit — no longer a conflict
    canvas = read_canvas(root)
    assert canvas.node(a).position == Position(x=0, y=0)
    await store.redo("demo", USER)
    assert read_canvas(root).node(a).position == Position(x=500, y=500)


async def test_a_formatting_only_hand_edit_of_canvas_json_is_skipped_on_undo(store):
    """BUG-026: whitespace and key order change no node or edge, so the
    entry has no canvas ops. A later canvas command re-serializes the file;
    held to its bytes, the entry's undo would be a conflict. It has nothing
    to reverse, so the undo skips it and says so."""
    root = store.project_root("demo")
    a = await make_agent(store, "a")
    b = await make_agent(store, "b")
    graph = read_canvas(root)
    reformatted = json.dumps(
        json.loads(graph.model_dump_json(exclude_none=True)), indent=4, sort_keys=True
    )
    (root / "canvas.json").write_text(reformatted, encoding="utf-8")
    await store.apply(ReconcileDiskChange(project="demo", paths=["canvas.json"]), DISK)
    disk_edit = store.history("demo").entries[-1]
    assert disk_edit.reversible and disk_edit.canvas == []
    await store.apply(MoveNode(project="demo", node=b, position=Position(x=9, y=9)), USER)
    await store.undo("demo", USER)  # the move
    entry, _ = await store.undo("demo", USER)  # the hand edit — skipped, not a conflict
    assert entry.undo_of == [disk_edit.id] and entry.skipped == ["canvas.json"]
    assert disk_edit.id in undone_ids(store.history("demo").entries)
    canvas = read_canvas(root)
    assert canvas.node(a).position == Position(x=0, y=0)
    assert canvas.node(b).position == Position(x=0, y=0)
    await store.redo("demo", USER)  # the hand edit again: nothing to put back either
    assert disk_edit.id not in undone_ids(store.history("demo").entries)
    assert read_canvas(root).node(a).position == Position(x=0, y=0)


async def test_a_formatting_only_canvas_edit_still_conflicts_after_an_unrecorded_graph_change(store):
    """The skip holds only while the graph is the one the edit left: a node
    moved outside the log since is named, not silently kept."""
    root = store.project_root("demo")
    a = await make_agent(store, "a")
    graph = read_canvas(root)
    (root / "canvas.json").write_text(graph.model_dump_json(indent=4), encoding="utf-8")
    await store.apply(ReconcileDiskChange(project="demo", paths=["canvas.json"]), DISK)
    graph.node(a).position = Position(x=3, y=3)
    (root / "canvas.json").write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    with pytest.raises(PathError) as exc:
        await store.undo("demo", USER)
    assert exc.value.code == "history_conflict" and "canvas.json" in exc.value.message
    assert read_canvas(root).node(a).position == Position(x=3, y=3)


async def test_a_hand_edit_that_only_reorders_the_nodes_array_is_skipped_on_undo(store):
    """The order of the arrays draws nothing: file layout, like whitespace
    (`_formatting_only`). Its undo is skipped, not a conflict."""
    root = store.project_root("demo")
    await make_agent(store, "a")
    await make_agent(store, "b")
    graph = read_canvas(root)
    graph.nodes.reverse()
    (root / "canvas.json").write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    await store.apply(ReconcileDiskChange(project="demo", paths=["canvas.json"]), DISK)
    assert store.history("demo").entries[-1].canvas == []
    await store.apply(MoveNode(project="demo", node=graph.nodes[0].id, position=Position(x=1, y=1)), USER)
    await store.undo("demo", USER)
    entry, _ = await store.undo("demo", USER)
    assert entry.skipped == ["canvas.json"]


def _whole_file_canvas_entry(store, before: bytes, seq: int) -> HistoryEntry:
    """A canvas.json write with no canvas ops whose graph changed — what a
    hand edit leaves when one side did not parse: reverted by its blob."""
    root = store.project_root("demo")
    blobs = store.history("demo").blobs
    return HistoryEntry(
        id=f"h_fallback{seq}",
        seq=seq,
        at="2026-09-25T00:00:00Z",
        author=DISK,
        command="ReconcileDiskChange",
        summary="hand edit",
        files=[
            FileOp(
                op="write",
                path="canvas.json",
                before=blobs.put(before),
                after=hashlib.sha256((root / "canvas.json").read_bytes()).hexdigest(),
                captured=True,
            )
        ],
        reversible=True,
    )


async def test_the_dry_run_sees_the_graph_a_whole_file_restore_puts_back(store):
    """The dry run walks the graph the apply pass will see: an older entry's
    node ops are checked against the graph a newer whole-file restore puts
    back — not against today's, where the node it moves is gone."""
    root = store.project_root("demo")
    a = await make_agent(store, "a")
    await store.apply(MoveNode(project="demo", node=a, position=Position(x=5, y=5)), USER)
    move = store.history("demo").entries[-1]
    before = (root / "canvas.json").read_bytes()
    graph = read_canvas(root)
    graph.nodes = []
    (root / "canvas.json").write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    fallback = _whole_file_canvas_entry(store, before, move.seq + 1)
    blobs = store.history("demo").blobs
    entries = [move, fallback]
    assert dry_run(root, read_canvas(root), entries, [], blobs) == []


async def test_both_passes_agree_on_a_formatting_only_edit_under_a_whole_file_restore(
    store, monkeypatch
):
    """Newest first: the fallback puts the graph back to the one the
    formatting-only edit left, so the apply pass skips that edit — and the
    dry run, walking the same graph, must reach the same answer rather than
    compare the edit with today's graph."""
    import wocai.store.revert as revert_module

    root = store.project_root("demo")
    a = await make_agent(store, "a")
    graph = read_canvas(root)
    (root / "canvas.json").write_text(graph.model_dump_json(indent=4), encoding="utf-8")
    await store.apply(ReconcileDiskChange(project="demo", paths=["canvas.json"]), DISK)
    formatting = store.history("demo").entries[-1]
    assert formatting.canvas == []
    before = (root / "canvas.json").read_bytes()
    graph.node(a).position = Position(x=8, y=8)
    (root / "canvas.json").write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    fallback = _whole_file_canvas_entry(store, before, formatting.seq + 1)
    seen = []
    real = revert_module._formatting_only

    def spy(entry, before_graph, current):
        seen.append((entry.id, real(entry, before_graph, current)))
        return seen[-1][1]

    monkeypatch.setattr(revert_module, "_formatting_only", spy)
    entries = [formatting, fallback]
    assert dry_run(root, read_canvas(root), entries, [], store.history("demo").blobs) == []
    assert seen == [(fallback.id, False), (formatting.id, True)]


async def test_undo_range_over_a_hand_edit_and_a_later_move_restores_both(store):
    root = store.project_root("demo")
    a = await make_agent(store, "a")
    edited = read_canvas(root)
    edited.node(a).position = Position(x=500, y=500)
    (root / "canvas.json").write_text(edited.model_dump_json(indent=2, exclude_none=True), encoding="utf-8")
    await store.apply(ReconcileDiskChange(project="demo", paths=["canvas.json"]), DISK)
    first = store.history("demo").entries[-1]
    await store.apply(MoveNode(project="demo", node=a, position=Position(x=7, y=7)), USER)
    # Newest first: the move goes back to (500, 500), then the hand edit to (0, 0).
    await store.undo_range("demo", USER, from_entry_id=first.id)
    assert read_canvas(root).node(a).position == Position(x=0, y=0)


async def test_a_missing_blob_of_an_older_op_on_the_same_path_refuses_the_range(store):
    root = store.project_root("demo")
    await store.apply(WriteFile(project="demo", path="files/a.md", text="zero"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    first_edit = store.history("demo").entries[-1]
    await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    (root / "history" / "blobs" / first_edit.files[0].before).unlink()  # the "zero" blob
    with pytest.raises(PathError) as exc:
        await store.undo_range("demo", USER, from_entry_id=first_edit.id)
    assert exc.value.code == "history_unavailable"
    assert (root / "files" / "a.md").read_text() == "two"
    assert store.history("demo").entries[-1].command == "WriteFile"
