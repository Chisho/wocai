import json
from pathlib import Path

import pytest

from tests.copilot_helpers import write_script
from tests.local_runs import run_manager, toolset_changes
from wocai.assistant.tools import ASSISTANT_TOOL_SPECS, AssistantToolset
from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Author,
    CreateProject,
    CreateRunFolder,
    ImportedFile,
    ImportFiles,
    UpdateAgentSettings,
    WriteRunState,
)
from wocai.store.config import ConfigStore
from wocai.store.runstate import RunState, StageRunRecord, StageState
from wocai.store.store import ProjectStore
from wocai.tooltypes import ToolCall

from tests.run_fixtures import make_run

USER = Author()
TURN = Author(kind="assistant", id="20260916-120000")


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    await store.apply(CreateProject(name="demo"), USER)
    runs = run_manager(store=store, config=config)
    toolset = AssistantToolset(store=store, runs=runs, project="demo", author=TURN)
    return store, config, runs, toolset


async def call(toolset: AssistantToolset, tool: str, **arguments):
    return await toolset.dispatch(
        ToolCall(name=tool, arguments=arguments)
    )


def payload(result) -> dict:
    assert not result.is_error, result.content
    return json.loads(result.content)


def test_the_tool_names_are_the_thirteen_of_the_spec():
    """SPEC §6a: Copilot reads and writes files with its own tools, and the
    memory is gone."""
    assert sorted(spec.name for spec in ASSISTANT_TOOL_SPECS) == sorted(
        [
            "get_canvas", "add_node", "update_node", "remove_node", "delete_stage", "connect",
            "disconnect", "move_node", "start_run", "resume_run", "wait_for_run", "get_run_status",
            "run_script",
        ]
    )


async def test_in_sandbox_mode_the_toolset_has_twelve_tools_and_no_run_script(world):
    """SPEC §6: a script runs in the sandboxed shell of the turn. A call of
    run_script is a tool that does not exist, and starts no run."""
    store, _, runs, toolset = world
    assert runs.sandbox is True
    names = [spec.name for spec in toolset.specs()]
    assert len(names) == 12 and "run_script" not in names
    result = await call(toolset, "run_script", path="agents/a/workspace/x.py")
    assert result.is_error
    assert "There is no tool called 'run_script'" in result.content and "run_script," not in result.content


async def test_add_agent_places_it_and_records_the_change(world):
    store, _, _, toolset = world
    out = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    assert out["path"] == "agents/extractor"
    canvas = read_canvas(store.project_root("demo"))
    agent = canvas.node(out["node_id"])
    assert agent is not None and agent.position == Position(x=0, y=0)
    assert [c.command for c in toolset_changes(toolset)] == ["CreateAgent"]
    assert toolset_changes(toolset)[0].summary == "added Agent 'extractor'"
    assert toolset_changes(toolset)[0].node_id == out["node_id"]


async def test_add_stage_numbers_with_gaps(world):
    store, _, _, toolset = world
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    first = payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    second = payload(await call(toolset, "add_node", type="stage", agent="extractor", name="report"))
    assert first["path"].endswith("/10-extract") and second["path"].endswith("/20-report")


async def test_add_script_goes_to_the_stage_or_the_workspace(world):
    store, _, _, toolset = world
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    attached = payload(
        await call(toolset, "add_node", type="script", agent="extractor", stage="10-extract", name="count")
    )
    assert attached["path"] == "agents/extractor/workflow/10-extract/scripts/count.py"
    helper = payload(await call(toolset, "add_node", type="script", agent="extractor", name="helper"))
    assert helper["path"] == "agents/extractor/workspace/helper.py"


async def test_add_output_is_refused_and_points_at_the_output_template(world):
    """D2: an Output is an entry of the template, never a node added here."""
    store, _, _, toolset = world
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    refused = await call(toolset, "add_node", type="output", agent="extractor", filename="report.md")
    assert refused.is_error and "output template" in refused.content
    assert [n.type for n in store.get_project("demo").canvas.nodes] == ["agent"]


async def test_update_node_sets_the_output_template(world):
    """D2/TASK-053: the same partial semantics `model`/`time_limit_minutes` get — the
    tool sends the whole list it was given, the handler merges it under the
    agent.json's model and time limit. An Output is never added with add_node;
    it docks the moment its template entry exists."""
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    declared = payload(
        await call(
            toolset,
            "update_node",
            node_id=agent["node_id"],
            outputs=[{"name": "report.md", "description": "The report."}],
        )
    )
    assert declared["outputs"] == [{"name": "report.md", "description": "The report."}]
    assert store.agent_settings("demo", "extractor").outputs[0].name == "report.md"
    assert toolset_changes(toolset)[-1].command == "UpdateAgentSettings"
    out_id = f"out:{agent['node_id']}:report.md"
    snap = json.loads((await call(toolset, "get_canvas")).content)
    node = next(n for n in snap["nodes"] if n["id"] == out_id)
    assert node["type"] == "output" and node["status"] == "placeholder"
    assert node["description"] == "The report."

    both = await call(
        toolset, "update_node", node_id=agent["node_id"], model="fake-agent", outputs=[]
    )
    assert both.is_error and "one" in both.content

    bad = await call(toolset, "update_node", node_id=agent["node_id"], outputs="not a list")
    assert bad.is_error and "list" in bad.content

    # A bare string is not the schema's shape ({name, description}
    # objects only) — refused, not treated as shorthand for {"name": ...}.
    not_objects = await call(
        toolset, "update_node", node_id=agent["node_id"], outputs=["report.md"]
    )
    assert not_objects.is_error and "object" in not_objects.content

    invalid = await call(
        toolset, "update_node", node_id=agent["node_id"], outputs=[{"name": "run.json"}]
    )
    assert invalid.is_error and "runtime" in invalid.content


async def test_connect_chains_a_derived_output_id_into_another_agent(world):
    store, _, _, toolset = world
    upstream = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(
        await call(
            toolset,
            "update_node",
            node_id=upstream["node_id"],
            outputs=[{"name": "report.md"}],
        )
    )
    downstream = payload(await call(toolset, "add_node", type="agent", name="summarizer"))
    out_id = f"out:{upstream['node_id']}:report.md"
    edge = payload(await call(toolset, "connect", source=out_id, target=downstream["node_id"], type="chain"))
    assert edge["type"] == "chain"
    canvas_edges = store.get_project("demo").canvas.edges
    assert any(e.source == out_id and e.target == downstream["node_id"] for e in canvas_edges)
    bad = await call(toolset, "connect", source=out_id, target=downstream["node_id"], type="data_in")
    assert bad.is_error and "data_in" in bad.content


async def test_update_node_sets_the_copilot_model_and_the_time_limit(world):
    """The model is a Copilot model name, free text (copilot-local design
    §8.2): no registry to check it against. The settings' own bounds still
    refuse what the agent cannot run on."""
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "update_node", node_id=agent["node_id"], model="gpt-5"))
    assert store.agent_settings("demo", "extractor").model == "gpt-5"
    payload(await call(toolset, "update_node", node_id=agent["node_id"], time_limit_minutes=30))
    settings = store.agent_settings("demo", "extractor")
    assert (settings.model, settings.time_limit_minutes) == ("gpt-5", 30)
    for change in ({"model": "m" * 101}, {"time_limit_minutes": 0}, {"model": 5}):
        refused = await call(toolset, "update_node", node_id=agent["node_id"], **change)
        assert refused.is_error, change
    assert store.agent_settings("demo", "extractor") == settings


async def test_update_node_takes_exactly_one_change(world):
    _, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    both = await call(toolset, "update_node", node_id=agent["node_id"], name="x", model="fake-agent")
    assert both.is_error and "one" in both.content
    none = await call(toolset, "update_node", node_id=agent["node_id"])
    assert none.is_error


async def test_update_node_renames_and_reorders_stages(world):
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    a = payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    b = payload(await call(toolset, "add_node", type="stage", agent="extractor", name="report"))
    payload(await call(toolset, "update_node", node_id=b["node_id"], name="summarize"))
    assert store.stage_folders("demo", "extractor") == ["10-extract", "20-summarize"]
    payload(
        await call(toolset, "update_node", node_id=agent["node_id"], order=["20-summarize", "10-extract"])
    )
    assert store.stage_folders("demo", "extractor") == ["10-summarize", "20-extract"]


async def test_connect_disconnect_and_move(world):
    store, _, _, toolset = world
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(path="source.pdf", content=b"%PDF")],
            place=Position(x=0, y=200),
        ),
        USER,
    )
    input_id = next(n.id for n in store.get_project("demo").canvas.nodes if n.type == "input")
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    edge = payload(await call(toolset, "connect", source=input_id, target=agent["node_id"], type="data_in"))
    assert edge["edge_id"].startswith("e_")
    assert toolset_changes(toolset)[-1].summary == "wired source.pdf → extractor"
    bad = await call(toolset, "connect", source=agent["node_id"], target=input_id, type="data_in")
    assert bad.is_error and "data_in" in bad.content
    payload(await call(toolset, "move_node", node_id=agent["node_id"], x=640, y=80))
    assert read_canvas(store.project_root("demo")).node(agent["node_id"]).position == Position(x=640, y=80)
    payload(await call(toolset, "disconnect", edge_id=edge["edge_id"]))
    assert read_canvas(store.project_root("demo")).edges == []


async def test_remove_node_keeps_the_backing_file_unless_asked(world):
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "remove_node", node_id=agent["node_id"]))
    assert (store.project_root("demo") / "agents" / "extractor").is_dir()
    assert read_canvas(store.project_root("demo")).nodes == []


async def test_structural_edits_are_refused_while_the_agent_is_running(world, monkeypatch, tmp_path):
    store, config, runs, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake-agent"), USER
    )
    # A run that waits until we let it: the fake Copilot of its stage waits
    # for a file in the workspace.
    import asyncio

    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(write_script(tmp_path, [{"wait_for": "release"}])))
    await runs.start("demo", "extractor", USER)
    refused = await call(toolset, "update_node", node_id=agent["node_id"], name="renamed")
    assert refused.is_error and "in progress" in refused.content
    (store.project_root("demo") / "agents/extractor/workspace/release").write_text("go")
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)


async def test_get_canvas_is_paths_and_settings_never_content(world):
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    payload(await call(toolset, "update_node", node_id=agent["node_id"], model="fake-agent"))
    snap = json.loads((await call(toolset, "get_canvas")).content)
    assert snap["project"] == "demo"
    assert snap["agents"]["extractor"]["model"] == "fake-agent"
    assert snap["agents"]["extractor"]["stages"] == ["10-extract"]
    assert snap["agents"]["extractor"]["latest_run"] is None
    assert {n["type"] for n in snap["nodes"]} == {"agent", "stage"}
    assert "position" not in snap["nodes"][0]
    assert "soul" not in json.dumps(snap).lower()


async def test_get_canvas_names_the_latest_runs_stage_outputs_and_output_descriptions(world):
    """TASK-053: the agent's derived Outputs carry their description, and the
    latest run's stage outputs are named too — both cheap, since D3a's run
    index already holds the whole RunState."""
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(
        await call(
            toolset,
            "update_node",
            node_id=agent["node_id"],
            outputs=[{"name": "report.md", "description": "The requirements report."}],
        )
    )
    await make_run(store, "r1", {"report.md": "one"}, agent="extractor", declared=("report.md",))
    snap = json.loads((await call(toolset, "get_canvas")).content)
    out_id = f"out:{agent['node_id']}:report.md"
    node = next(n for n in snap["nodes"] if n["id"] == out_id)
    assert node["description"] == "The requirements report."
    latest = snap["agents"]["extractor"]["latest_run"]
    assert latest["run_id"] == "r1" and latest["status"] == "finished"
    assert latest["stages"] == [
        {"folder": "10-work", "status": "finished", "outputs": ["agents/extractor/runs/r1/report.md"]}
    ]


async def test_get_canvas_names_the_latest_agent_run_and_the_latest_script_run_apart(world):
    """Phase 8C: a script run is not the agent's latest run."""
    store, _, _, toolset = world
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    snap = json.loads((await call(toolset, "get_canvas")).content)
    assert "latest_script_run" not in snap["agents"]["extractor"]
    await make_run(store, "r1", {"report.md": "one"}, agent="extractor")
    await make_run(store, "r2", {"out.txt": "two"}, agent="extractor", kind="script", status="failed")
    snap = json.loads((await call(toolset, "get_canvas")).content)
    agent = snap["agents"]["extractor"]
    assert agent["latest_run"]["run_id"] == "r1"
    assert agent["latest_script_run"] == {"run_id": "r2", "status": "failed"}


async def test_get_canvas_has_stale_and_the_latest_workflow_run_with_its_kind(world):
    """P17: the latest run is the newest workflow run (an agent run or a stage
    run, never a script run), with its kind; each node carries `stale`."""
    store, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(
        await call(toolset, "update_node", node_id=agent["node_id"], outputs=[{"name": "report.md"}])
    )
    await make_run(store, "r1", {"report.md": "one"}, agent="extractor", declared=("report.md",))
    full = store.list_runs("demo", "extractor")[0]
    stage = full.stages[0]
    later = RunState(
        run_id="r2", project="demo", agent="extractor", kind="stage", status="finished",
        created_at="2026-09-02T00:00:00Z", finished_at="2026-09-02T00:01:00Z",
        stages=[StageState(folder="05-prepare", status="finished", finished_at="2026-09-02T00:00:30Z")],
        stage_run=StageRunRecord(stage="05-prepare", position=1, total=2, source=None, copy_done=True),
    )
    # The full run knew 05-prepare before 10-work: the stage run of it is newer.
    await store.apply(
        WriteRunState(
            project="demo", agent="extractor", run_id="r1",
            state=full.model_copy(
                update={
                    "stages": [
                        StageState(folder="05-prepare", status="finished", finished_at="2026-09-01T00:00:10Z"),
                        stage,
                    ]
                }
            ),
        ),
        Author(kind="agent_run", id="r1"),
    )
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r2"), Author(kind="agent_run", id="r2"))
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r2", state=later),
        Author(kind="agent_run", id="r2"),
    )
    await make_run(store, "r3", {"out.txt": "x"}, agent="extractor", kind="script")
    snap = json.loads((await call(toolset, "get_canvas")).content)
    latest = snap["agents"]["extractor"]["latest_run"]
    assert (latest["run_id"], latest["kind"]) == ("r2", "stage")
    nodes = {n["id"]: n for n in snap["nodes"]}
    assert nodes[agent["node_id"]]["stale"] is None
    note = nodes[f"out:{agent['node_id']}:report.md"]["stale"]
    assert note == {
        "stage_run": "r2", "stage": "05-prepare", "made_by": "10-work", "run": "r1",
        "since": "2026-09-02T00:00:30Z", "based_on": "2026-09-01T00:00:10Z",
    }


async def test_every_mutation_is_authored_by_the_turn(world, monkeypatch):
    store, _, _, toolset = world
    seen: list[Author] = []
    original = store.apply

    async def spy(cmd, author):
        seen.append(author)
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    payload(await call(toolset, "add_node", type="stage", agent="extractor", name="extract"))
    assert seen and all(a == TURN for a in seen)


async def test_wrongly_shaped_arguments_are_a_tool_error_not_an_exception(world):
    """A pydantic ValidationError from a command constructed with the wrong
    argument shape must end the turn's tool call, not the turn itself."""
    _, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))

    order = await call(toolset, "update_node", node_id=agent["node_id"], order=[10, 20])
    assert order.is_error and "wrong shape" in order.content

    minutes = await call(toolset, "update_node", node_id=agent["node_id"], time_limit_minutes="ten")
    assert minutes.is_error and "time_limit_minutes" in minutes.content


async def test_an_unknown_tool_is_a_tool_error_not_an_exception(world):
    _, _, _, toolset = world
    unknown = await toolset.dispatch(ToolCall(name="finish_stage", arguments={}))
    assert unknown.is_error and "no tool called" in unknown.content


# -- add_node(type="input", path): a file that is in the project (TASK-078) --


def put(store: ProjectStore, relpath: str, text: str = "x\n") -> None:
    target = store.project_root("demo") / relpath
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


async def test_add_input_puts_files_on_the_canvas_with_the_type_of_their_place(world):
    store, _, _, toolset = world
    put(store, "files/a.csv")
    put(store, "files/sub/b.txt")
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    put(store, "agents/extractor/workspace/helper.py")
    one = payload(await call(toolset, "add_node", type="input", path="files/a.csv"))
    two = payload(await call(toolset, "add_node", type="input", path="files/sub/b.txt"))
    script = payload(await call(toolset, "add_node", type="input", path="agents/extractor/workspace/helper.py"))
    assert (one["type"], one["path"]) == ("input", "files/a.csv")
    assert (two["type"], two["path"]) == ("input", "files/sub/b.txt")
    assert (script["type"], script["path"]) == ("script", "agents/extractor/workspace/helper.py")

    canvas = read_canvas(store.project_root("demo"))
    first, second, third = (canvas.node(o["node_id"]) for o in (one, two, script))
    assert first.position != second.position  # a free place for each
    assert third.position.x > canvas.node(agent["node_id"]).position.x
    assert [c.command for c in toolset_changes(toolset)[1:]] == ["PlaceFile"] * 3
    assert toolset_changes(toolset)[1].paths == ["files/a.csv"] and toolset_changes(toolset)[1].node_id == one["node_id"]

    edge = payload(await call(toolset, "connect", source=one["node_id"], target=agent["node_id"], type="data_in"))
    assert edge["ok"]
    listed = payload(await call(toolset, "get_canvas"))
    assert "files/a.csv" not in listed["not_on_canvas"] and "files/sub/b.txt" not in listed["not_on_canvas"]


async def test_add_input_uses_the_given_position(world):
    store, _, _, toolset = world
    put(store, "files/a.csv")
    out = payload(
        await call(toolset, "add_node", type="input", path="files/a.csv", position={"x": 41, "y": 77})
    )
    assert read_canvas(store.project_root("demo")).node(out["node_id"]).position == Position(x=41, y=77)


async def test_add_input_lists_the_file_in_not_on_canvas_first(world):
    store, _, _, toolset = world
    put(store, "files/a.csv")
    assert "files/a.csv" in payload(await call(toolset, "get_canvas"))["not_on_canvas"]


async def test_add_input_refuses_a_path_a_node_already_shows_and_names_the_node(world):
    store, _, _, toolset = world
    put(store, "files/a.csv")
    first = payload(await call(toolset, "add_node", type="input", path="files/a.csv"))
    refused = await call(toolset, "add_node", type="input", path="./files/a.csv")
    assert refused.is_error and first["node_id"] in refused.content
    assert len(read_canvas(store.project_root("demo")).nodes) == 1


async def test_add_input_refuses_what_is_not_a_file_of_the_project(world):
    store, _, _, toolset = world
    put(store, "files/dir/inside.txt")
    put(store, "notes.txt")
    put(store, "agents/x/soul.md")
    before = (store.project_root("demo") / "canvas.json").read_bytes()
    for path, word in (
        ("files/missing.csv", "not a file"),
        ("files/dir", "not a file"),
        ("../x", "x"),
        ("/etc/passwd", "passwd"),
        ("canvas.json", "canvas.json"),
        ("history/anything", "history"),
        ("notes.txt", "notes.txt"),
        ("agents/x/soul.md", "soul.md"),
    ):
        refused = await call(toolset, "add_node", type="input", path=path)
        assert refused.is_error and word in refused.content, (path, refused.content)
    absent = await call(toolset, "add_node", type="input")
    assert absent.is_error and "'path'" in absent.content
    assert (store.project_root("demo") / "canvas.json").read_bytes() == before
    assert not (store.project_root("demo") / "files" / "missing.csv").exists()


async def test_the_refusal_for_a_file_with_no_node_states_the_rule(world):
    store, _, _, toolset = world
    for path in ("canvas.json",):
        refused = await call(toolset, "add_node", type="input", path=path)
        assert refused.is_error and path in refused.content
        assert "agent or a stage" not in refused.content
        assert "under files/" in refused.content and "scripts/" in refused.content

