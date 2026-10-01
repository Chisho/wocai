import json
import shutil
from pathlib import Path

import pytest

from wocai.store.canvas import Canvas, Node, Position, output_id, read_canvas, write_canvas
from wocai.store.commands import (
    Author,
    Connect,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    DeleteRun,
    ReconcileDiskChange,
    UpdateAgentSettings,
    WriteFile,
    WriteRunState,
)
from wocai.store.paths import PathError
from wocai.store.runstate import RunState
from wocai.store.store import NodeView, ProjectStore
from tests.run_fixtures import make_run

USER = Author()


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    return ProjectStore(projects_root=root)


@pytest.fixture
async def demo(store: ProjectStore) -> ProjectStore:
    await store.apply(CreateProject(name="demo"), USER)
    return store


async def test_a_node_whose_file_exists_is_ok(demo):
    root = demo.project_root("demo")
    (root / "files" / "spec.pdf").write_bytes(b"%PDF-")
    write_canvas(
        root,
        Canvas(nodes=[Node(id="n_1", type="input", path="files/spec.pdf", position=Position(x=0, y=0))]),
    )
    node = demo.get_project("demo").canvas.nodes[0]
    assert node.status == "ok"
    assert node.label == "spec.pdf"


async def test_a_node_whose_file_vanished_is_marked_missing(demo):
    root = demo.project_root("demo")
    write_canvas(root, Canvas(nodes=[Node(id="n_1", type="input", path="files/gone.pdf")]))
    node = demo.get_project("demo").canvas.nodes[0]
    assert node.status == "missing"
    assert node.label == "gone.pdf"


async def test_status_is_never_written_back_into_canvas_json(demo):
    root = demo.project_root("demo")
    write_canvas(root, Canvas(nodes=[Node(id="n_1", type="input", path="files/gone.pdf")]))
    demo.get_project("demo")
    raw = (root / "canvas.json").read_text(encoding="utf-8")
    assert "status" not in raw
    assert "label" not in raw


async def test_files_with_no_node_are_not_on_canvas(demo):
    root = demo.project_root("demo")
    (root / "files" / "placed.txt").write_text("a", encoding="utf-8")
    (root / "files" / "loose.txt").write_text("b", encoding="utf-8")
    write_canvas(root, Canvas(nodes=[Node(id="n_1", type="input", path="files/placed.txt")]))
    assert demo.get_project("demo").not_on_canvas == ["files/loose.txt"]


async def test_not_on_canvas_reaches_into_subfolders(demo):
    root = demo.project_root("demo")
    (root / "files" / "nested").mkdir()
    (root / "files" / "nested" / "deep.txt").write_text("c", encoding="utf-8")
    assert demo.get_project("demo").not_on_canvas == ["files/nested/deep.txt"]


async def test_reading_a_text_file_returns_its_content(demo):
    root = demo.project_root("demo")
    (root / "files" / "notes.md").write_text("# hello", encoding="utf-8")
    content = demo.read_file("demo", "files/notes.md")
    assert content.text == "# hello"
    assert content.binary is False


async def test_reading_a_binary_file_reports_binary_without_content(demo):
    root = demo.project_root("demo")
    (root / "files" / "blob.bin").write_bytes(b"\x00\x01\x02\xff")
    content = demo.read_file("demo", "files/blob.bin")
    assert content.binary is True
    assert content.text is None


async def test_reading_a_traversal_path_is_refused(demo):
    """`..` is rejected syntactically by validate_segment, before resolution —
    hence invalid_name, not path_outside_project. The containment check is
    defence in depth behind that (it catches symlink escapes)."""
    with pytest.raises(PathError) as exc:
        demo.read_file("demo", "../../etc/passwd")
    assert exc.value.code == "invalid_name"


async def test_reading_an_absolute_path_is_refused(demo):
    """The other rejection family: absolute paths never had a segment to
    validate, so they are refused by normalize_relpath itself."""
    with pytest.raises(PathError) as exc:
        demo.read_file("demo", "/etc/passwd")
    assert exc.value.code == "path_outside_project"


# -- read_bytes and its size cap (D8a's raw-file route, fix round 1) --------


async def test_read_bytes_under_the_cap_returns_the_whole_file(demo):
    root = demo.project_root("demo")
    (root / "files" / "a.bin").write_bytes(b"hello")
    assert demo.read_bytes("demo", "files/a.bin", max_bytes=10) == b"hello"


async def test_read_bytes_at_exactly_the_cap_returns_the_whole_file(demo):
    root = demo.project_root("demo")
    (root / "files" / "a.bin").write_bytes(b"hello")
    assert demo.read_bytes("demo", "files/a.bin", max_bytes=5) == b"hello"


async def test_read_bytes_refuses_a_file_over_the_cap(demo):
    """The ordinary case: `stat()` alone already says no, so the file is
    never opened for the oversize case at all."""
    root = demo.project_root("demo")
    (root / "files" / "big.bin").write_bytes(b"x" * 1000)
    with pytest.raises(PathError) as exc:
        demo.read_bytes("demo", "files/big.bin", max_bytes=10)
    assert exc.value.code == "file_too_large"


async def test_read_bytes_never_reads_more_than_the_cap_plus_one(demo, monkeypatch):
    """The security fix's actual contract, and the gap it closes together:
    `stat()` under-reporting a 1MB file's size — as it would for a file that
    grew between the check and the read — must not let the oversize file
    through, AND must not pull it fully into memory to notice. The open
    handle is asked for exactly `max_bytes + 1` bytes, never the file's real
    size, and the read-time check still catches what the (faked) stat did
    not."""
    from contextlib import contextmanager

    from wocai.store import confined

    root = demo.project_root("demo")
    (root / "files" / "big.bin").write_bytes(b"x" * 1_000_000)
    # The (faked) stat: the handle's fileno is a 5-byte file's.
    (root / "files" / "small.bin").write_bytes(b"x" * 5)
    requested: list[int] = []
    real_open_file = confined.open_file

    class SpyHandle:
        def __init__(self, real, stat_from):
            self._real = real
            self._stat_from = stat_from

        def fileno(self):
            return self._stat_from.fileno()

        def read(self, n=-1):
            requested.append(n)
            return self._real.read(n)

    @contextmanager
    def spying_open_file(project_root, relpath):
        with real_open_file(project_root, relpath) as handle:
            if relpath != "files/big.bin":
                yield handle
                return
            with real_open_file(project_root, "files/small.bin") as small:
                yield SpyHandle(handle, small)

    monkeypatch.setattr(confined, "open_file", spying_open_file)
    with pytest.raises(PathError) as exc:
        demo.read_bytes("demo", "files/big.bin", max_bytes=10)
    assert exc.value.code == "file_too_large"
    assert requested == [11]


# -- derived Outputs, broken edges, the run index, Not declared (TASK-052) -------


@pytest.fixture
async def agent(demo: ProjectStore) -> str:
    """Agent `extractor` whose template declares report.md; returns its node id."""
    result = await demo.apply(
        CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER
    )
    await demo.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            outputs=[{"name": "report.md", "description": "The report."}],
        ),
        USER,
    )
    return result.node_id


def outputs(store: ProjectStore) -> dict[str, NodeView]:
    return {n.label: n for n in store.get_project("demo").canvas.nodes if n.type == "output"}


def settings_path(store: ProjectStore) -> Path:
    return store.project_root("demo") / "agents/extractor/agent.json"


async def test_an_output_exists_before_any_run_as_a_placeholder(demo, agent):
    view = outputs(demo)["report.md"]
    assert view.status == "placeholder" and view.resolved_path is None
    assert view.id == output_id(agent, "report.md") and view.parent == agent
    assert view.path == "agents/extractor/agent.json" and view.position is None


async def test_outputs_follow_the_template_order(demo, agent):
    await demo.apply(
        UpdateAgentSettings(
            project="demo", agent="extractor", outputs=[{"name": "b.csv"}, {"name": "a.csv"}]
        ),
        USER,
    )
    labels = [n.label for n in demo.get_project("demo").canvas.nodes if n.type == "output"]
    assert labels == ["b.csv", "a.csv"]


async def test_a_succeeded_run_resolves_the_output_with_no_canvas_write(demo, agent):
    before = (demo.project_root("demo") / "canvas.json").read_bytes()
    await make_run(demo, "r1", {"report.md": "one"})
    view = outputs(demo)["report.md"]
    assert view.status == "ok" and view.resolved_path == "agents/extractor/runs/r1/report.md"
    assert (demo.project_root("demo") / "canvas.json").read_bytes() == before


async def test_a_failed_run_is_shown_only_when_pinned(demo, agent):
    """R6: under the latest-success rule a failed run's file is no answer —
    unless the user pins that run."""
    await make_run(demo, "r1", {"report.md": "half"}, status="failed")
    assert outputs(demo)["report.md"].status == "placeholder"
    node = outputs(demo)["report.md"]
    await demo.apply(demo.pin_command("demo", node.id, "r1"), USER)
    view = outputs(demo)["report.md"]
    assert view.status == "ok" and view.resolved_path == "agents/extractor/runs/r1/report.md"


async def test_a_newest_succeeded_run_without_the_file_leaves_a_placeholder(demo, agent):
    await make_run(demo, "r1", {"report.md": "one"})
    await make_run(demo, "r2", {"other.md": "two"})
    assert outputs(demo)["report.md"].status == "placeholder"


async def test_a_pinned_output_whose_run_vanished_on_disk_is_missing(demo, agent):
    await make_run(demo, "r1", {"report.md": "one"})
    await demo.apply(demo.pin_command("demo", outputs(demo)["report.md"].id, "r1"), USER)
    shutil.rmtree(demo.project_root("demo") / "agents/extractor/runs/r1")
    view = outputs(demo)["report.md"]
    assert view.status == "missing"
    assert view.resolved_path == "agents/extractor/runs/r1/report.md" and view.pin == "r1"


async def test_a_template_edit_on_disk_shows_the_new_output_and_breaks_the_old_edge(demo, agent):
    """D2: the template is read, never mirrored — an edit made in VS Code
    shows at once, with no reconcile code; the chain edge from the removed
    entry is shown broken and left in canvas.json for the user to delete."""
    reviewer = await demo.apply(
        CreateAgent(project="demo", name="reviewer", position=Position(x=400, y=0)), USER
    )
    await demo.apply(
        Connect(
            project="demo",
            source=output_id(agent, "report.md"),
            target=reviewer.node_id,
            type="chain",
        ),
        USER,
    )
    assert [e.status for e in demo.get_project("demo").canvas.edges] == ["ok"]
    settings = json.loads(settings_path(demo).read_text(encoding="utf-8"))
    settings["outputs"] = [{"name": "summary.md", "description": "", "pin": None}]
    settings_path(demo).write_text(json.dumps(settings), encoding="utf-8")
    view = demo.get_project("demo")
    assert [n.label for n in view.canvas.nodes if n.type == "output"] == ["summary.md"]
    assert [(e.source, e.status) for e in view.canvas.edges] == [
        (output_id(agent, "report.md"), "missing")
    ]
    assert len(read_canvas(demo.project_root("demo")).edges) == 1


def agent_view(store: ProjectStore) -> NodeView:
    (node,) = [n for n in store.get_project("demo").canvas.nodes if n.type == "agent"]
    return node


async def test_an_agent_json_that_does_not_parse_shows_the_agent_with_no_outputs(demo, agent):
    assert agent_view(demo).template_error is None
    settings_path(demo).write_text("{not json", encoding="utf-8")
    view = demo.get_project("demo")
    assert [n.type for n in view.canvas.nodes] == ["agent"]
    error = view.canvas.nodes[0].template_error
    assert error.startswith("agents/extractor/agent.json is not valid settings: ")
    assert "JSON" in error


@pytest.mark.parametrize(
    ("broken", "names"),
    [
        ('{"outputs": [{"description": "no name"}]}', "outputs.0.name"),
        ('{"outputs": [{"name": "a.md"}, {"name": "A.md"}]}', "names 'A.md' twice"),
        (bytes([0xFF, 0xFE]) + b"{}", "not UTF-8 text"),
        (None, "agents/extractor/agent.json is missing"),
    ],
)
async def test_a_broken_agent_json_says_what_is_wrong_on_the_agent_node(demo, agent, broken, names):
    """The agent shows no Outputs, and the node names why (Phase 7) — an
    empty template with no sign reads as "this agent produces nothing"."""
    path = settings_path(demo)
    if broken is None:
        path.unlink()
    elif isinstance(broken, bytes):
        path.write_bytes(broken)
    else:
        path.write_text(broken, encoding="utf-8")
    node = agent_view(demo)
    assert names in node.template_error
    assert [n.type for n in demo.get_project("demo").canvas.nodes] == ["agent"]
    path.write_text("{}", encoding="utf-8")
    assert agent_view(demo).template_error is None


async def test_a_terminal_run_state_refreshes_the_canvas_and_a_spend_update_does_not(demo, agent):
    """D3: the canvas.changed that refreshes docked Outputs fires when a run
    ends — not on every model call's spend update."""
    await demo.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), USER)
    state = RunState(run_id="r1", project="demo", agent="extractor", kind="agent", status="running", created_at="t")
    runner = Author(kind="agent_run", id="r1")
    first = await demo.apply(WriteRunState(project="demo", agent="extractor", run_id="r1", state=state), runner)
    again = await demo.apply(WriteRunState(project="demo", agent="extractor", run_id="r1", state=state), runner)
    done = state.model_copy(update={"status": "finished"})
    last = await demo.apply(WriteRunState(project="demo", agent="extractor", run_id="r1", state=done), runner)
    assert (first.canvas_changed, again.canvas_changed, last.canvas_changed) == (True, False, True)


async def test_the_run_index_follows_the_stores_own_writes(demo, agent):
    await make_run(demo, "r1", {"report.md": "one"})
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r1"]
    await make_run(demo, "r2", {"report.md": "two"})
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r2", "r1"]
    assert outputs(demo)["report.md"].resolved_path == "agents/extractor/runs/r2/report.md"
    await demo.apply(DeleteRun(project="demo", agent="extractor", run_id="r2"), USER)
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r1"]
    assert outputs(demo)["report.md"].resolved_path == "agents/extractor/runs/r1/report.md"


async def test_the_watcher_seeing_a_run_folder_arrive_drops_the_agents_run_index(demo, agent):
    """D3a: a run folder copied in by hand is a change under runs/ the
    watcher reports; the index is rebuilt from disk, and the Output follows."""
    await make_run(demo, "r1", {"report.md": "one"})
    assert outputs(demo)["report.md"].resolved_path == "agents/extractor/runs/r1/report.md"
    runs = demo.project_root("demo") / "agents/extractor/runs"
    shutil.copytree(runs / "r1", runs / "r9")
    state = json.loads((runs / "r9" / "run.json").read_text(encoding="utf-8"))
    state.update(run_id="r9", created_at="2099-01-01T00:00:00Z")
    (runs / "r9" / "run.json").write_text(json.dumps(state), encoding="utf-8")
    await demo.apply(
        ReconcileDiskChange(project="demo", paths=["agents/extractor/runs/r9"]),
        Author(kind="disk_edit", id="watcher"),
    )
    assert outputs(demo)["report.md"].resolved_path == "agents/extractor/runs/r9/report.md"
    assert [r.run_id for r in demo.list_runs("demo", "extractor")][0] == "r9"


async def test_a_hand_edit_of_run_json_is_seen_without_a_watcher_event(demo, agent):
    """BUG-031: the watcher reports no file change under runs/, so the index
    compares each run.json's stamp on read and re-reads the ones that moved."""
    await make_run(demo, "r1", {"report.md": "one"})
    await make_run(demo, "r2", {"report.md": "two"})
    demo.list_runs("demo", "extractor")  # builds the index
    kept = demo._runs[("demo", "extractor")]["r2"]
    assert outputs(demo)["report.md"].resolved_path == "agents/extractor/runs/r2/report.md"
    assert demo._runs[("demo", "extractor")]["r2"] is kept  # unchanged: not re-read
    state_file = demo.project_root("demo") / "agents/extractor/runs/r2/run.json"
    state = json.loads(state_file.read_text(encoding="utf-8"))
    state["status"] = "failed"
    state_file.write_text(json.dumps(state), encoding="utf-8")
    runs = {r.run_id: r.status for r in demo.list_runs("demo", "extractor")}
    assert runs == {"r1": "finished", "r2": "failed"}
    assert outputs(demo)["report.md"].resolved_path == "agents/extractor/runs/r1/report.md"
    state_file.write_text("{not json", encoding="utf-8")
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r1"]
    state["status"] = "finished"
    state_file.write_text(json.dumps(state), encoding="utf-8")
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r2", "r1"]
    state_file.unlink()
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r1"]
    # The store's own write keeps the stamp it left: no re-read after it.
    (r1,) = demo.list_runs("demo", "extractor")
    runner = Author(kind="agent_run", id="r1")
    failed = RunState.model_validate(r1.model_dump()).model_copy(update={"status": "failed"})
    await demo.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r1", state=failed), runner
    )
    written = demo._runs[("demo", "extractor")]["r1"]
    assert [r.status for r in demo.list_runs("demo", "extractor")] == ["failed"]
    assert demo._runs[("demo", "extractor")]["r1"] is written


async def test_a_run_json_written_back_after_a_delete_is_seen(demo, agent):
    """W1: a run.json that vanished keeps its folder's place in the index, so
    writing it back — by hand, no watcher event — is seen."""
    await make_run(demo, "r1", {"report.md": "one"})
    state_file = demo.project_root("demo") / "agents/extractor/runs/r1/run.json"
    saved = state_file.read_bytes()
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r1"]
    state_file.unlink()
    assert demo.list_runs("demo", "extractor") == []
    assert outputs(demo)["report.md"].status == "placeholder"
    state_file.write_bytes(saved)
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r1"]
    assert outputs(demo)["report.md"].resolved_path == "agents/extractor/runs/r1/report.md"


async def test_a_run_folder_indexed_before_its_run_json_is_seen_once_written(demo, agent):
    """W1: the index can be built while a run folder has no run.json yet (a
    run created, its first state not written); the file written later — by
    hand here, so no WriteRunState updates the index — is still seen."""
    await make_run(demo, "r1", {"report.md": "one"})
    runs = demo.project_root("demo") / "agents/extractor/runs"
    (runs / "r2").mkdir()
    (runs / "r2" / "report.md").write_text("two", encoding="utf-8")
    demo._drop_runs("demo")  # as the watcher's report of the new folder does
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r1"]
    assert "r2" in demo._runs[("demo", "extractor")]
    state = json.loads((runs / "r1" / "run.json").read_text(encoding="utf-8"))
    state.update(run_id="r2", created_at="2099-01-01T00:00:00Z")
    (runs / "r2" / "run.json").write_text(json.dumps(state), encoding="utf-8")
    assert [r.run_id for r in demo.list_runs("demo", "extractor")] == ["r2", "r1"]
    assert outputs(demo)["report.md"].resolved_path == "agents/extractor/runs/r2/report.md"


async def test_one_project_read_stats_each_run_json_once(demo, agent, monkeypatch):
    """The index is refreshed once per agent per `get_project` and handed
    to every Output and the Not declared list — not once per Output (a stat
    per run each time, slow on a Windows bind mount)."""
    import wocai.store.store as store_module

    await demo.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            outputs=[{"name": f"out{i}.md", "description": "d"} for i in range(5)],
        ),
        USER,
    )
    for run_id in ("r1", "r2", "r3"):
        await make_run(demo, run_id, {"out0.md": "x"})
    demo.get_project("demo")  # builds the index
    stamped: list[str] = []
    real = store_module._stamp

    def counting(root, path):
        stamped.append(path)
        return real(root, path)

    monkeypatch.setattr(store_module, "_stamp", counting)
    view = demo.get_project("demo")
    assert sum(n.type == "output" for n in view.canvas.nodes) == 5
    assert len(stamped) == 3


async def test_the_run_index_is_a_cache_a_fresh_store_reads_the_same_view(demo, agent):
    await make_run(demo, "r1", {"report.md": "one", "scratch.py": "x"})
    await make_run(demo, "r2", {"report.md": "two"}, status="failed")
    fresh = ProjectStore(projects_root=demo.projects_root)
    assert fresh.get_project("demo") == demo.get_project("demo")
    assert fresh.list_runs("demo") == demo.list_runs("demo")


async def test_not_declared_lists_only_what_nothing_on_the_canvas_shows(demo, agent):
    """D5: of the latest run, a template name (shown by its Output), a
    stage-declared file (shown on the stage row) and the runtime's records
    stay out of the Not declared list; an undeclared file is listed."""
    await make_run(
        demo,
        "r1",
        {"report.md": "one", "items.csv": "a", "scratch.py": "x"},
        declared=("items.csv",),
    )
    assert demo.get_project("demo").not_declared == ["agents/extractor/runs/r1/scratch.py"]


async def test_a_file_an_output_resolves_to_is_never_not_declared(demo, agent):
    """A pinned run that is not the latest still shows its file on the
    Output; the latest run's same-named file is a template name."""
    await make_run(demo, "r1", {"report.md": "one"})
    await make_run(demo, "r2", {"report.md": "two", "notes.md": "n"})
    await demo.apply(demo.pin_command("demo", outputs(demo)["report.md"].id, "r1"), USER)
    assert demo.get_project("demo").not_declared == ["agents/extractor/runs/r2/notes.md"]


# -- script runs (Phase 8C): Outputs and the Not declared list know the run's kind --------


async def test_outputs_ignore_a_newer_finished_script_run(demo, agent):
    """An agent run finished with report.md; a script run finished later and
    also wrote report.md. The Output stays on the agent run."""
    await make_run(demo, "20260927-100000", {"report.md": "agent"})
    await make_run(demo, "20260927-110000", {"report.md": "script"}, kind="script")
    view = outputs(demo)["report.md"]
    assert view.resolved_path == "agents/extractor/runs/20260927-100000/report.md"


async def test_not_declared_lists_the_latest_run_of_each_kind(demo, agent):
    agent_run, script_run = "20260927-100000", "20260927-110000"
    await make_run(demo, agent_run, {"report.md": "one", "extra.txt": "x"})
    await make_run(
        demo, script_run, {"made.txt": "m", "stdout.txt": "out", "stderr.txt": ""}, kind="script"
    )
    not_declared = demo.get_project("demo").not_declared
    assert f"agents/extractor/runs/{agent_run}/extra.txt" in not_declared
    assert f"agents/extractor/runs/{script_run}/made.txt" in not_declared
    assert f"agents/extractor/runs/{script_run}/stdout.txt" not in not_declared
    assert f"agents/extractor/runs/{script_run}/stderr.txt" not in not_declared


async def test_not_declared_shows_only_the_newest_run_of_one_kind(demo, agent):
    await make_run(demo, "20260927-090000", {"old.txt": "x"}, kind="script")
    await make_run(demo, "20260927-100000", {"new.txt": "x"}, kind="script")
    assert demo.get_project("demo").not_declared == ["agents/extractor/runs/20260927-100000/new.txt"]


async def test_an_agent_runs_own_stdout_txt_is_not_declared(demo, agent):
    await make_run(demo, "20260927-100000", {"stdout.txt": "mine"})
    assert demo.get_project("demo").not_declared == ["agents/extractor/runs/20260927-100000/stdout.txt"]


async def test_a_starting_run_with_no_run_json_is_the_newest_agent_run(demo, agent):
    """The folder of the newest run exists before its first run.json: it is
    the agent run that is starting, and the Not declared list shows what it makes."""
    await make_run(demo, "20260927-090000", {"old.txt": "x"})
    await make_run(demo, "20260927-100000", {"made.txt": "x"}, kind="script")
    runner = Author(kind="agent_run", id="20260927-110000")
    await demo.apply(CreateRunFolder(project="demo", agent="extractor", run_id="20260927-110000"), runner)
    await demo.apply(
        WriteFile(project="demo", path="agents/extractor/runs/20260927-110000/early.txt", text="x"),
        runner,
    )
    assert demo.get_project("demo").not_declared == [
        "agents/extractor/runs/20260927-100000/made.txt",
        "agents/extractor/runs/20260927-110000/early.txt",
    ]


async def test_a_run_folder_with_no_run_json_that_is_not_the_newest_is_not_shown(demo, agent):
    runner = Author(kind="agent_run", id="20260927-090000")
    await demo.apply(CreateRunFolder(project="demo", agent="extractor", run_id="20260927-090000"), runner)
    await demo.apply(
        WriteFile(project="demo", path="agents/extractor/runs/20260927-090000/stray.txt", text="x"),
        runner,
    )
    await make_run(demo, "20260927-100000", {"made.txt": "x"})
    assert demo.get_project("demo").not_declared == ["agents/extractor/runs/20260927-100000/made.txt"]
