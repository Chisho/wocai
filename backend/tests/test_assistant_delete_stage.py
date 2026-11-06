"""BUG-050: a stage folder runs whether or not it has a node. The Assistant
sees the folders with no node, `delete_stage` removes one by agent and folder,
and `remove_node` says what it left behind. The real turn through the fake
Copilot is in test_copilot_turns.py."""

import asyncio
import json
from pathlib import Path

import pytest

from tests.copilot_helpers import write_script
from tests.junctions import make_junction
from tests.local_runs import run_manager, toolset_changes
from wocai.assistant.changelog import summarize
from wocai.assistant.tools import AssistantToolset
from wocai.store import confined
from wocai.store.canvas import read_canvas
from wocai.store.commands import Author, CreateProject, DeleteStage, UpdateAgentSettings, WriteFile
from wocai.store.config import ConfigStore
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.tooltypes import ToolCall

USER = Author()
TURN = Author(kind="assistant", id="20261106-120000")
WORKFLOW = "agents/extractor/workflow"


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
    return await toolset.dispatch(ToolCall(name=tool, arguments=arguments))


def payload(result) -> dict:
    assert not result.is_error, result.content
    return json.loads(result.content)


async def agent_with_stages(toolset: AssistantToolset, *names: str) -> dict[str, str]:
    """An agent `extractor` with these stages: each stage folder and its node id."""
    payload(await call(toolset, "add_node", type="agent", name="extractor"))
    nodes = {}
    for name in names:
        made = payload(await call(toolset, "add_node", type="stage", agent="extractor", name=name))
        nodes[made["path"].rsplit("/", 1)[1]] = made["node_id"]
    return nodes


def files_of(root: Path) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))


async def test_delete_stage_removes_a_folder_that_has_no_node(world):
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract", "verify", "report")
    payload(await call(toolset, "remove_node", node_id=nodes["20-verify"]))
    assert store.stage_folders("demo", "extractor") == ["10-extract", "20-verify", "30-report"]

    out = payload(await call(toolset, "delete_stage", agent="extractor", folder="20-verify"))

    assert out["agent"] == "extractor" and out["folder"] == "20-verify"
    assert store.stage_folders("demo", "extractor") == ["10-extract", "30-report"]
    change = toolset_changes(toolset)[-1]
    assert change.command == "DeleteStage"
    assert change.summary == "deleted stage 20-verify of 'extractor'"
    assert change.paths == [f"{WORKFLOW}/20-verify"]


async def test_delete_stage_removes_the_node_when_there_is_one(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract", "report")
    payload(await call(toolset, "delete_stage", agent="extractor", folder="10-extract"))
    paths = [node.path for node in read_canvas(store.project_root("demo")).nodes]
    assert paths == ["agents/extractor", f"{WORKFLOW}/20-report"]


async def test_delete_stage_keeps_the_runs_of_the_agent(world):
    """Only the stage folder goes: a run folder is a record (SPEC §6)."""
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    record = root / "agents/extractor/runs/20261106-110000/10-extract/out.md"
    record.parent.mkdir(parents=True)
    record.write_text("kept\n", encoding="utf-8")
    payload(await call(toolset, "delete_stage", agent="extractor", folder="10-extract"))
    assert record.read_text(encoding="utf-8") == "kept\n"


async def test_undo_restores_the_folder_and_its_node(world):
    """One entry with the turn's author: undo brings back the rules and the
    node, with its id and its parent."""
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    rules = root / f"{WORKFLOW}/10-extract/rules.md"
    await store.apply(
        WriteFile(project="demo", path=f"{WORKFLOW}/10-extract/rules.md", text="# The real rules\n"), TURN
    )
    before = files_of(root / "agents")
    node = read_canvas(root).node(nodes["10-extract"])

    payload(await call(toolset, "delete_stage", agent="extractor", folder="10-extract"))
    assert not rules.exists()
    entry = store.history("demo").entries[-1]
    assert entry.command == "DeleteStage" and entry.author == TURN

    await store.undo("demo", USER)
    assert files_of(root / "agents") == before
    assert rules.read_text(encoding="utf-8") == "# The real rules\n"
    assert read_canvas(root).node(nodes["10-extract"]) == node
    assert store.stage_folders("demo", "extractor") == ["10-extract"]


@pytest.mark.parametrize(
    "folder",
    [
        ".",
        "..",
        "../workspace",
        "../..",
        "10-extract/..",
        "10-extract/scripts",
        "10-extract\\scripts",
        "C:\\Windows",
        "/10-extract",
        "extract",
        "10-EXTRACT",
        "99-missing",
    ],
)
async def test_a_bad_folder_name_fails_closed(world, folder):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    before = files_of(root / "agents")
    entries = len(store.history("demo").entries)
    result = await call(toolset, "delete_stage", agent="extractor", folder=folder)
    assert result.is_error, result.content
    assert files_of(root / "agents") == before
    assert len(store.history("demo").entries) == entries
    assert [c.command for c in toolset_changes(toolset)].count("DeleteStage") == 0


@pytest.mark.parametrize("agent", ["..", "../extractor", "extractor/workflow", "missing"])
async def test_a_bad_agent_name_fails_closed(world, agent):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    before = files_of(root / "agents")
    result = await call(toolset, "delete_stage", agent=agent, folder="10-extract")
    assert result.is_error, result.content
    assert files_of(root / "agents") == before


async def test_a_folder_in_the_workflow_that_is_no_stage_is_refused(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    notes = store.project_root("demo") / WORKFLOW / "notes"
    notes.mkdir()
    result = await call(toolset, "delete_stage", agent="extractor", folder="notes")
    assert result.is_error and "numbered stage folder" in result.content
    assert notes.is_dir()


async def test_a_junction_named_like_a_stage_is_refused_and_its_target_stays(world, tmp_path):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep\n", encoding="utf-8")
    make_junction(store.project_root("demo") / WORKFLOW / "20-link", outside)
    result = await call(toolset, "delete_stage", agent="extractor", folder="20-link")
    assert result.is_error, result.content
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep\n"


async def test_the_delete_route_has_the_same_folder_check(world):
    """One rule in the handler: the DELETE route and the tool cannot differ."""
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    for folder in (".", "10-extract/scripts"):
        with pytest.raises(PathError):
            await store.apply(DeleteStage(project="demo", agent="extractor", folder=folder), USER)
    assert (store.project_root("demo") / WORKFLOW / "10-extract/scripts").is_dir()


async def test_a_live_run_refuses_delete_stage(world, monkeypatch, tmp_path):
    store, _, runs, toolset = world
    await agent_with_stages(toolset, "extract")
    await store.apply(UpdateAgentSettings(project="demo", agent="extractor", model="fake-agent"), USER)
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(write_script(tmp_path, [{"wait_for": "release"}])))
    await runs.start("demo", "extractor", USER)
    refused = await call(toolset, "delete_stage", agent="extractor", folder="10-extract")
    assert refused.is_error and "in progress" in refused.content
    assert store.stage_folders("demo", "extractor") == ["10-extract"]
    (store.project_root("demo") / "agents/extractor/workspace/release").write_text("go")
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)


async def test_a_held_folder_is_a_tool_result_not_a_crash(world, monkeypatch):
    """Windows refuses to delete a file that a program holds open. The turn
    gets a message and goes on."""
    _, _, _, toolset = world
    await agent_with_stages(toolset, "extract")

    def held(root, relpath):
        raise PermissionError(13, "held by another program")

    monkeypatch.setattr(confined, "rmtree", held)
    result = await call(toolset, "delete_stage", agent="extractor", folder="10-extract")
    assert result.is_error and "held by another program" in result.content


async def test_get_canvas_lists_a_stage_folder_that_has_no_node(world):
    """The order of `stages` is the order of execution. A folder with no node
    is in it, and `stages_not_on_canvas` marks it."""
    _, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract", "verify", "compare")
    payload(await call(toolset, "remove_node", node_id=nodes["30-compare"]))
    payload(await call(toolset, "remove_node", node_id=nodes["20-verify"]))
    agent = payload(await call(toolset, "get_canvas"))["agents"]["extractor"]
    assert agent["stages"] == ["10-extract", "20-verify", "30-compare"]
    assert agent["stages_not_on_canvas"] == ["20-verify", "30-compare"]

    payload(await call(toolset, "delete_stage", agent="extractor", folder="20-verify"))
    agent = payload(await call(toolset, "get_canvas"))["agents"]["extractor"]
    assert agent["stages"] == ["10-extract", "30-compare"]
    assert agent["stages_not_on_canvas"] == ["30-compare"]


async def test_get_canvas_does_not_list_a_stage_that_has_a_node(world):
    _, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    agent = payload(await call(toolset, "get_canvas"))["agents"]["extractor"]
    assert agent["stages_not_on_canvas"] == []


async def test_remove_node_says_that_the_folder_stays_and_the_stage_still_runs(world):
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract")
    out = payload(await call(toolset, "remove_node", node_id=nodes["10-extract"]))
    assert out["deleted_files"] is False
    assert out["stage_still_runs"] is True
    assert "folder stays" in out["note"] and "still runs" in out["note"]
    assert "delete_stage" in out["note"]
    assert store.stage_folders("demo", "extractor") == ["10-extract"]
    summary = toolset_changes(toolset)[-1].summary
    assert summary == (
        "removed stage '10-extract' from the canvas only: its folder stays and the stage still runs"
    )
    assert "still runs" in summarize(toolset_changes(toolset))


async def test_remove_node_with_delete_backing_leaves_no_note(world):
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract")
    out = payload(await call(toolset, "remove_node", node_id=nodes["10-extract"], delete_backing=True))
    assert out == {"ok": True, "node_id": nodes["10-extract"], "deleted_files": True}
    assert toolset_changes(toolset)[-1].summary == "removed stage '10-extract' and deleted its files"
    assert store.stage_folders("demo", "extractor") == []


async def test_remove_node_of_a_stage_whose_folder_is_gone_says_nothing_about_a_folder(world):
    """The node showed "missing": no folder stays and nothing runs."""
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    confined.rmtree(root, f"{WORKFLOW}/10-extract")
    out = payload(await call(toolset, "remove_node", node_id=nodes["10-extract"]))
    assert out == {"ok": True, "node_id": nodes["10-extract"], "deleted_files": False}
    assert toolset_changes(toolset)[-1].summary == "removed stage '10-extract'"


async def test_remove_node_of_an_input_says_nothing_about_a_stage(world):
    _, _, _, toolset = world
    agent = payload(await call(toolset, "add_node", type="agent", name="extractor"))
    out = payload(await call(toolset, "remove_node", node_id=agent["node_id"]))
    assert out == {"ok": True, "node_id": agent["node_id"], "deleted_files": False}
