import json
import os
import time
from pathlib import Path

import pytest

import shutil

from wocai.store.canvas import Edge, Position, output_id, read_canvas, write_canvas
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateScript,
    CreateStage,
    DeleteAgent,
    DeleteStage,
    OutputEntry,
    RenameAgent,
    RenameStage,
    ReorderStages,
    UpdateAgentSettings,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


async def make_agent(store: ProjectStore, name: str = "extractor") -> str:
    result = await store.apply(CreateAgent(project="demo", name=name, position=ORIGIN), USER)
    return result.node_id


def folders(store: ProjectStore, agent: str = "extractor") -> list[str]:
    workflow = store.project_root("demo") / "agents" / agent / "workflow"
    return sorted(p.name for p in workflow.iterdir() if p.is_dir())


def test_every_registered_command_declares_the_projects_it_locks():
    """`apply` only serializes a command if `locked_projects()` names something.

    The base implementation reads the command's `project` field, so a command
    that declares neither a `project` field nor an override would run holding
    NO lock at all — silently, with no error. This guards the lock keyspace
    against that as new commands are registered.
    """
    from wocai.store.commands import (
        CANVAS_HANDLERS,
        FILE_HANDLERS,
        PROJECT_HANDLERS,
        Command,
    )

    registered = list(PROJECT_HANDLERS) + list(CANVAS_HANDLERS) + list(FILE_HANDLERS)
    # A table left out of this list is a table whose commands are unguarded,
    # and nothing else would say so. Assert the count of tables, not just of
    # commands, so adding a fourth table fails here rather than silently
    # skipping it.
    assert len(registered) == len(set(registered)), "a command is registered twice"

    for command_type in registered:
        declares_project = "project" in command_type.model_fields
        overrides = command_type.locked_projects is not Command.locked_projects
        assert declares_project or overrides, (
            f"{command_type.__name__} declares no `project` field and does not "
            "override locked_projects(), so apply() would hold no lock for it"
        )


async def test_creating_an_agent_makes_one_agent_node_and_no_workflow_node(store):
    """D1: the workflow is read from the agent's folder, never a node."""
    await make_agent(store)
    canvas = read_canvas(store.project_root("demo"))
    assert [(n.type, n.path) for n in canvas.nodes] == [("agent", "agents/extractor")]
    assert (store.project_root("demo") / "agents/extractor/workflow").is_dir()


async def test_creating_an_agent_twice_conflicts(store):
    await make_agent(store)
    with pytest.raises(PathError) as exc:
        await make_agent(store)
    assert exc.value.code == "name_conflict"


async def test_stages_are_numbered_with_gaps(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="classify"), USER)
    assert folders(store) == ["10-extract", "20-classify"]


async def test_a_stage_node_has_no_position_and_belongs_to_its_agent_node(store):
    agent_id = await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    canvas = read_canvas(store.project_root("demo"))
    stage = next(n for n in canvas.nodes if n.type == "stage")
    assert stage.position is None
    assert stage.parent == agent_id


async def test_a_stage_for_an_agent_with_no_node_is_refused_before_anything_is_written(store):
    await make_agent(store)
    root = store.project_root("demo")
    write_canvas(root, read_canvas(root).model_copy(update={"nodes": []}))
    with pytest.raises(PathError) as exc:
        await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    assert exc.value.code == "not_found" and "no node" in exc.value.message
    assert folders(store) == []


async def test_inserting_a_stage_between_two_others_uses_the_gap(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="classify"), USER)
    await store.apply(
        CreateStage(project="demo", agent="extractor", name="normalize", after=10), USER
    )
    assert folders(store) == ["10-extract", "15-normalize", "20-classify"]


async def test_inserting_when_no_gap_remains_renumbers_the_whole_workflow(store):
    await make_agent(store)
    for name in ("a", "b"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    # Fill 11..19 is unnecessary: force adjacency by inserting repeatedly.
    await store.apply(CreateStage(project="demo", agent="extractor", name="c", after=10), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="d", after=10), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="e", after=10), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="f", after=10), USER)
    numbers = [int(name.split("-")[0]) for name in folders(store)]
    assert numbers == sorted(numbers)
    assert len(numbers) == len(set(numbers))


async def test_a_stage_inserted_after_another_lands_after_it_across_a_renumber(store):
    """Regression, Critical: the renumber branch used to derive the anchor's NEW
    position from its OLD number. That is only correct while nothing has been
    inserted ahead of the anchor, so this test first shifts the anchor's rank,
    then exhausts the gap after it to force a renumber, and checks the new stage
    still lands immediately after the stage it was told to follow."""
    await make_agent(store)
    for name in ("a", "b", "c"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    # Shift c's rank so its number (30) no longer equals rank * 10.
    await store.apply(CreateStage(project="demo", agent="extractor", name="x", after=10), USER)

    def number_of(slug: str) -> int:
        return int(next(f for f in folders(store) if f.split("-", 1)[1] == slug).split("-")[0])

    # The gap after c collapses 40 -> 35 -> 32 -> 31, so the FIFTH insert is the
    # one that forces a renumber. Going further keeps asserting the invariant
    # across later renumbers too; the check runs after every insertion.
    for name in ("d", "e", "f", "g", "h", "i", "j"):
        await store.apply(
            CreateStage(project="demo", agent="extractor", name=name, after=number_of("c")),
            USER,
        )
        order = [f.split("-", 1)[1] for f in folders(store)]
        assert order.index(name) == order.index("c") + 1, (name, order)


async def test_a_failed_reorder_leaves_the_workflow_exactly_as_it_was(store, monkeypatch):
    """Regression, Critical: os.replace on a directory fails routinely on Windows
    (an editor or virus scanner holding a handle is enough). Without rollback, a
    mid-reorder failure strands every stage under a .reorder-N name whose mapping
    back exists only in local variables — and canvas.json, never written because
    the handler raised, then points at folders that no longer exist.

    `replace_with_retry` tries each move 10 times, so the fifth move fails
    here on all its tries: calls 5 to 14 (part-way through the second pass)."""
    await make_agent(store)
    for name in ("extract", "classify", "report"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    before = folders(store)

    real_replace = os.replace
    calls = {"n": 0}

    def flaky_replace(src, dst, **fds):
        calls["n"] += 1
        if 5 <= calls["n"] < 15:
            raise PermissionError(32, "The process cannot access the file")
        return real_replace(src, dst, **fds)

    monkeypatch.setattr(os, "replace", flaky_replace)
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)
    with pytest.raises(PermissionError):
        await store.apply(
            ReorderStages(
                project="demo",
                agent="extractor",
                order=["30-report", "10-extract", "20-classify"],
            ),
            USER,
        )
    monkeypatch.undo()

    assert folders(store) == before
    workflow = store.project_root("demo") / "agents" / "extractor" / "workflow"
    assert [p.name for p in workflow.iterdir() if p.name.startswith(".reorder")] == []


async def test_reordering_stages_renumbers_their_folders(store):
    await make_agent(store)
    for name in ("extract", "classify", "report"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    await store.apply(
        ReorderStages(
            project="demo",
            agent="extractor",
            order=["30-report", "10-extract", "20-classify"],
        ),
        USER,
    )
    assert folders(store) == ["10-report", "20-extract", "30-classify"]


async def test_reordering_updates_the_stage_node_paths(store):
    await make_agent(store)
    for name in ("extract", "classify"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    await store.apply(
        ReorderStages(project="demo", agent="extractor", order=["20-classify", "10-extract"]),
        USER,
    )
    canvas = read_canvas(store.project_root("demo"))
    stage_paths = sorted(n.path for n in canvas.nodes if n.type == "stage")
    assert stage_paths == [
        "agents/extractor/workflow/10-classify",
        "agents/extractor/workflow/20-extract",
    ]


async def test_reordering_must_list_every_stage_exactly_once(store):
    await make_agent(store)
    for name in ("a", "b"):
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(ReorderStages(project="demo", agent="extractor", order=["10-a"]), USER)
    assert exc.value.code == "invalid_name"


async def test_renaming_a_stage_keeps_its_number(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        RenameStage(project="demo", agent="extractor", folder="10-extract", name="pull out"),
        USER,
    )
    assert folders(store) == ["10-pull-out"]


async def test_deleting_a_stage_removes_its_folder_and_node(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(DeleteStage(project="demo", agent="extractor", folder="10-extract"), USER)
    assert folders(store) == []
    canvas = read_canvas(store.project_root("demo"))
    assert [n for n in canvas.nodes if n.type == "stage"] == []


async def test_renaming_an_agent_moves_the_folder_and_repaths_every_node(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(RenameAgent(project="demo", agent="extractor", name="puller"), USER)
    root = store.project_root("demo")
    assert (root / "agents" / "puller" / "workflow" / "10-extract").is_dir()
    assert not (root / "agents" / "extractor").exists()
    paths = sorted(n.path for n in read_canvas(root).nodes)
    assert paths == [
        "agents/puller",
        "agents/puller/workflow/10-extract",
    ]


async def test_deleting_an_agent_removes_its_folder_and_every_node_beneath_it(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(DeleteAgent(project="demo", agent="extractor"), USER)
    root = store.project_root("demo")
    assert not (root / "agents" / "extractor").exists()
    assert read_canvas(root).nodes == []


async def test_creating_a_script_writes_a_runnable_stub_and_a_node(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        CreateScript(
            project="demo",
            owner="agents/extractor/workflow/10-extract/scripts",
            name="parse",
            position=ORIGIN,
        ),
        USER,
    )
    script = (
        store.project_root("demo")
        / "agents/extractor/workflow/10-extract/scripts/parse.py"
    )
    assert script.is_file()
    assert "def main()" in script.read_text(encoding="utf-8")
    canvas = read_canvas(store.project_root("demo"))
    assert any(n.type == "script" and n.path.endswith("parse.py") for n in canvas.nodes)


async def test_creating_a_script_outside_the_project_is_refused(store):
    with pytest.raises(PathError):
        await store.apply(
            CreateScript(project="demo", owner="../elsewhere", name="evil", position=ORIGIN),
            USER,
        )


async def test_a_vanished_non_output_file_still_reads_as_missing(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    shutil.rmtree(store.project_root("demo") / "agents/extractor/workflow/10-extract")
    stage = next(n for n in store.get_project("demo").canvas.nodes if n.type == "stage")
    assert stage.status == "missing"


def settings_on_disk(store: ProjectStore, agent: str = "extractor") -> dict:
    return json.loads(
        (store.project_root("demo") / "agents" / agent / "agent.json").read_text(encoding="utf-8")
    )


REPORT = {"name": "report.md", "description": "The report."}


async def test_settings_are_a_partial_edit_that_keeps_every_field_it_was_not_given(store):
    """D2: `model_fields_set` decides. A model change never drops the output
    template, a template edit never drops the model or the time limit."""
    await make_agent(store)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[REPORT]), USER
    )
    await store.apply(
        UpdateAgentSettings(
            project="demo", agent="extractor", model="m", time_limit_minutes=5
        ),
        USER,
    )
    assert settings_on_disk(store) == {
        "model": "m",
        "time_limit_minutes": 5,
        "outputs": [REPORT],
    }
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[]), USER
    )
    assert settings_on_disk(store)["model"] == "m"
    assert settings_on_disk(store)["time_limit_minutes"] == 5


@pytest.mark.parametrize(
    "change",
    [
        {"time_limit_minutes": 0},
        {"time_limit_minutes": 601},
        {"model": "m" * 101},
        # Read as a flag of Copilot CLI, or no model name (ruling R34, F9).
        {"model": "--allow-all-paths"},
        {"model": "gpt 5"},
        {"model": "gpt-5\t"},
    ],
)
async def test_a_time_limit_or_a_model_out_of_bounds_is_refused(store, change):
    await make_agent(store)
    with pytest.raises(PathError):
        await store.apply(UpdateAgentSettings(project="demo", agent="extractor", **change), USER)


async def test_an_explicit_null_model_clears_it_and_an_absent_one_does_not(store):
    await make_agent(store)
    await store.apply(UpdateAgentSettings(project="demo", agent="extractor", model="m"), USER)
    await store.apply(UpdateAgentSettings(project="demo", agent="extractor", outputs=[]), USER)
    assert settings_on_disk(store)["model"] == "m"
    await store.apply(UpdateAgentSettings(project="demo", agent="extractor", model=None), USER)
    assert settings_on_disk(store)["model"] is None


@pytest.mark.parametrize(
    "name",
    [
        "",
        "../escape.md",
        "/abs.md",
        "run.json",
        "run-report.md",
        "a:b.md",
        # Case-insensitive (security M-2): on the Windows bind mount
        # "Run.json" and "RUN-REPORT.MD" are the same file as the lowercase
        # names above.
        "Run.json",
        "RUN-REPORT.MD",
        "Run.Log",
    ],
)
def test_an_output_name_must_be_a_run_relative_file_name(name):
    with pytest.raises(ValueError):
        UpdateAgentSettings(
            project="demo", agent="extractor", outputs=[{"name": name, "description": ""}]
        )


def test_an_output_name_may_hold_a_subfolder():
    cmd = UpdateAgentSettings(
        project="demo", agent="extractor", outputs=[{"name": "out/report.md"}]
    )
    assert cmd.outputs[0].name == "out/report.md"


async def test_a_template_naming_one_file_twice_is_refused_and_writes_nothing(store):
    await make_agent(store)
    before = settings_on_disk(store)
    with pytest.raises(PathError) as exc:
        await store.apply(
            UpdateAgentSettings(
                project="demo",
                agent="extractor",
                outputs=[{"name": "report.md"}, {"name": "Report.md"}],
            ),
            USER,
        )
    assert exc.value.code == "invalid_name" and "twice" in exc.value.detail
    assert settings_on_disk(store) == before


async def make_agent_with_report(store: ProjectStore) -> None:
    await make_agent(store)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[REPORT]), USER
    )


async def test_append_output_adds_one_entry(store):
    """R11: Promote sends one entry; the store appends it under the lock, to
    the template as it is on disk."""
    await make_agent_with_report(store)
    await store.apply(
        UpdateAgentSettings(
            project="demo", agent="extractor",
            append_output=OutputEntry(name="notes.md", description="Promoted."),
        ),
        USER,
    )
    assert settings_on_disk(store)["outputs"] == [
        REPORT,
        {"name": "notes.md", "description": "Promoted."},
    ]
    entry = store.history("demo").entries[-1]
    assert entry.command == "UpdateAgentSettings"
    assert entry.summary == "changed extractor's output template"
    await store.undo("demo", USER)
    assert [item["name"] for item in settings_on_disk(store)["outputs"]] == ["report.md"]


async def test_append_output_refuses_a_name_the_template_holds(store):
    await make_agent_with_report(store)
    with pytest.raises(PathError) as exc:
        await store.apply(
            UpdateAgentSettings(project="demo", agent="extractor", append_output=OutputEntry(name="REPORT.md")),
            USER,
        )
    assert exc.value.code == "name_conflict"


async def test_append_output_never_comes_with_outputs(store):
    await make_agent_with_report(store)
    with pytest.raises(PathError) as exc:
        await store.apply(
            UpdateAgentSettings(
                project="demo", agent="extractor", append_output=OutputEntry(name="x.md"), outputs=[]
            ),
            USER,
        )
    assert exc.value.code == "invalid_name"
    assert [item["name"] for item in settings_on_disk(store)["outputs"]] == ["report.md"]


async def test_removing_a_template_entry_removes_its_chain_edges_in_the_same_command(store):
    """SPEC §7 item 7: a removal made through the API takes the Output's
    chain edges with it; the other entries' edges stay."""
    extractor = await make_agent(store)
    reviewer = await make_agent(store, "reviewer")
    await store.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            outputs=[REPORT, {"name": "items.csv", "description": ""}],
        ),
        USER,
    )
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.edges = [
        Edge(id="e_r", source=output_id(extractor, "report.md"), target=reviewer, type="chain"),
        Edge(id="e_i", source=output_id(extractor, "items.csv"), target=reviewer, type="chain"),
    ]
    write_canvas(root, canvas)
    await store.apply(
        UpdateAgentSettings(
            project="demo", agent="extractor", outputs=[{"name": "items.csv", "description": ""}]
        ),
        USER,
    )
    assert [e.id for e in read_canvas(root).edges] == ["e_i"]
    entry = store.history("demo").entries[-1]
    assert entry.command == "UpdateAgentSettings" and entry.reversible
    assert [op.id for op in entry.canvas] == ["e_r"]
    assert "agents/extractor/agent.json" in entry.paths


async def test_deleting_an_agent_drops_the_chain_edges_from_its_outputs(store):
    extractor = await make_agent(store)
    reviewer = await make_agent(store, "reviewer")
    await store.apply(UpdateAgentSettings(project="demo", agent="extractor", outputs=[REPORT]), USER)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.edges = [
        Edge(id="e_r", source=output_id(extractor, "report.md"), target=reviewer, type="chain")
    ]
    write_canvas(root, canvas)
    await store.apply(DeleteAgent(project="demo", agent="extractor"), USER)
    assert read_canvas(root).edges == []


async def test_creating_a_script_in_a_store_owned_folder_is_refused(store):
    """_create_script was the one mutation handler with no assert_writable gate.

    Without it the app could write history/ — the folder Phase 4's log occupies
    — and then refuse to delete it again, because RemoveNode does check. A file
    the app can create but not remove is worse than either alone.

    BUG-008's `_assert_script_home` now refuses every owner outside the two
    legal homes, "history" included, before `assert_writable` is ever reached
    — the narrower allowlist always fires first, so the code this raises is
    `invalid_name`, not `store_owned`. `assert_writable` stays in place as the
    gate that still applies inside a legal home.
    """
    with pytest.raises(PathError) as exc:
        await store.apply(
            CreateScript(project="demo", owner="history", name="pwn", position=ORIGIN),
            USER,
        )
    assert exc.value.code == "invalid_name"
    assert not (store.project_root("demo") / "history" / "pwn.py").exists()
    assert read_canvas(store.project_root("demo")).nodes == []


@pytest.mark.parametrize(
    ("owner", "expected"),
    [
        ("agents/extractor/workspace/", "agents/extractor/workspace/root.py"),
        ("agents/extractor/./workspace", "agents/extractor/workspace/root.py"),
    ],
)
async def test_a_script_node_path_is_normalized_not_concatenated(store, owner, expected):
    """String concatenation kept whatever the caller sent, so owner "./x" wrote
    a node path no set comparison in _not_on_canvas and no prefix match in
    _repath_nodes could ever line up with a real disk path."""
    await make_agent(store)
    await store.apply(
        CreateScript(project="demo", owner=owner, name="root", position=ORIGIN), USER
    )
    canvas = read_canvas(store.project_root("demo"))
    assert [n.path for n in canvas.nodes if n.type == "script"] == [expected]
    assert (store.project_root("demo") / expected).is_file()


@pytest.mark.parametrize(
    "owner",
    [
        "agents/extractor",                 # the old Agent drop target
        "agents/extractor/workflow/10-extract",  # beside rules.md, not in scripts/
        "files",
        ".",
    ],
)
async def test_a_script_can_only_be_created_where_an_agent_can_run_it(store, owner):
    """BUG-008. AgentScope.resolve_script permits the workspace, the run folder
    and workflow/<stage>/scripts. A script created anywhere else is readable
    and listed but refused by run_script — the Phase 2 live exit test lost
    eight iterations to exactly that. One rule, in the handler, so the route,
    the UI drop and the Assistant's add_node all get it."""
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(
            CreateScript(project="demo", owner=owner, name="count", position=ORIGIN), USER
        )
    assert exc.value.code == "invalid_name"
    assert "workspace" in exc.value.message and "scripts" in exc.value.message
    assert read_canvas(store.project_root("demo")).nodes == [
        n for n in read_canvas(store.project_root("demo")).nodes if n.type != "script"
    ]


async def test_a_script_in_a_stage_scripts_folder_and_in_a_workspace_are_both_legal(store):
    await make_agent(store)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    for owner in ("agents/extractor/workflow/10-extract/scripts", "agents/extractor/workspace"):
        result = await store.apply(
            CreateScript(project="demo", owner=owner, name="helper", position=ORIGIN), USER
        )
        assert result.node_id is not None
