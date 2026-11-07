"""BUG-050: a stage folder runs whether or not it has a node. The Assistant
sees the folders with no node, `delete_stage` removes one by agent and folder,
and `remove_node` says what it left behind. The real turn through the fake
Copilot is in test_copilot_turns.py."""

import asyncio
import json
import os
from pathlib import Path

import pytest

from tests.copilot_helpers import write_script
from tests.junctions import held_exclusively, make_junction, short_name
from tests.local_runs import run_manager, toolset_changes
from wocai.assistant.changelog import summarize
from wocai.assistant.tools import AssistantToolset
from wocai.store import confined
from wocai.store.canvas import read_canvas, write_canvas
from wocai.store.commands import (
    Author,
    CreateProject,
    CreateScript,
    DeleteStage,
    UpdateAgentSettings,
    WriteFile,
)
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


def sized_file(path: Path, size: int) -> None:
    """A sparse file: quick, also at a size above the history cap."""
    with path.open("wb") as handle:
        handle.truncate(size)


def set_node_path(store: ProjectStore, node_id: str, path: str) -> None:
    """A hand edit of canvas.json."""
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.node(node_id).path = path
    write_canvas(root, canvas)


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


@pytest.mark.parametrize(
    "agent", ["..", "../extractor", "extractor/workflow", "missing", "EXTRACTOR", "Extractor"]
)
async def test_a_bad_agent_name_fails_closed(world, agent):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    before = files_of(root / "agents")
    result = await call(toolset, "delete_stage", agent=agent, folder="10-extract")
    assert result.is_error, result.content
    assert files_of(root / "agents") == before


async def test_the_8_3_name_of_an_agent_fails_closed(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    short = short_name(root / "agents/extractor")
    if short is None:
        pytest.skip("this volume makes no 8.3 names")
    before = files_of(root / "agents")
    result = await call(toolset, "delete_stage", agent=short, folder="10-extract")
    assert result.is_error and "No agent named" in result.content
    assert files_of(root / "agents") == before


async def test_another_spelling_of_the_agent_does_not_pass_the_live_run_guard(world, monkeypatch, tmp_path):
    """A run is held under the exact name, and the guard compares text. The
    refusal keeps the folder, the node and the mirror as they are."""
    store, _, runs, toolset = world
    await agent_with_stages(toolset, "extract")
    await store.apply(UpdateAgentSettings(project="demo", agent="extractor", model="fake-agent"), USER)
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(write_script(tmp_path, [{"wait_for": "release"}])))
    await runs.start("demo", "extractor", USER)
    root = store.project_root("demo")
    spellings = ["EXTRACTOR", short_name(root / "agents/extractor")]
    for agent in filter(None, spellings):
        refused = await call(toolset, "delete_stage", agent=agent, folder="10-extract")
        assert refused.is_error and "No agent named" in refused.content
        assert store.stage_folders("demo", "extractor") == ["10-extract"]
    assert f"{WORKFLOW}/10-extract" in [node.path for node in read_canvas(root).nodes]
    (root / "agents/extractor/workspace/release").write_text("go")
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)


@pytest.mark.parametrize("kind", ["stage", "script"])
async def test_add_node_takes_the_exact_agent_name(world, kind):
    """A script node under `agents/Extractor/` would have a path that no
    prefix of the agent matches."""
    store, _, _, toolset = world
    await agent_with_stages(toolset)
    root = store.project_root("demo")
    before = files_of(root / "agents")
    result = await call(toolset, "add_node", type=kind, agent="Extractor", name="late")
    assert result.is_error and "No agent named" in result.content
    assert files_of(root / "agents") == before


async def test_the_script_route_takes_the_exact_agent_name(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset)
    root = store.project_root("demo")
    with pytest.raises(PathError, match="No agent named"):
        await store.apply(
            CreateScript(
                project="demo", owner="agents/Extractor/workspace", name="x", position={"x": 0, "y": 0}
            ),
            USER,
        )
    assert not (root / "agents/extractor/workspace/x.py").exists()


async def test_agent_settings_take_the_exact_agent_name(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset)
    with pytest.raises(PathError, match="No agent named"):
        await store.apply(UpdateAgentSettings(project="demo", agent="Extractor", model="m"), USER)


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


async def test_a_run_that_starts_during_the_wait_for_the_lock_refuses_delete_stage(world):
    """The guard before the lock passes, then the command waits behind a
    copy, and a run starts. The guard under the lock sees that run."""
    store, _, runs, toolset = world
    await agent_with_stages(toolset, "extract")
    async with store._hold(("demo",)):
        waiting = asyncio.create_task(call(toolset, "delete_stage", agent="extractor", folder="10-extract"))
        await asyncio.sleep(0)
        assert not waiting.done()
        runs._starting.add("demo/extractor")
    refused = await waiting
    runs._starting.discard("demo/extractor")
    assert refused.is_error and "in progress" in refused.content
    assert store.stage_folders("demo", "extractor") == ["10-extract"]


@pytest.mark.parametrize(
    "tool,arguments",
    [
        ("add_node", {"type": "stage", "agent": "extractor", "name": "late"}),
        ("update_node", {"node_id": "{agent}", "name": "renamed"}),
        ("update_node", {"node_id": "{stage}", "name": "renamed"}),
        ("update_node", {"node_id": "{agent}", "order": ["10-extract"]}),
        ("remove_node", {"node_id": "{stage}", "delete_backing": True}),
        ("remove_node", {"node_id": "{agent}", "delete_backing": True}),
    ],
)
async def test_a_structural_tool_checks_again_under_the_lock(world, tool, arguments):
    store, _, runs, toolset = world
    stage = (await agent_with_stages(toolset, "extract"))["10-extract"]
    root = store.project_root("demo")
    ids = {"{stage}": stage, "{agent}": next(n.id for n in read_canvas(root).nodes if n.type == "agent")}
    filled = {key: ids.get(value, value) if isinstance(value, str) else value for key, value in arguments.items()}
    before = files_of(root / "agents")
    async with store._hold(("demo",)):
        waiting = asyncio.create_task(call(toolset, tool, **filled))
        await asyncio.sleep(0)
        assert not waiting.done()
        runs._starting.add("demo/extractor")
    refused = await waiting
    runs._starting.discard("demo/extractor")
    assert refused.is_error and "in progress" in refused.content
    assert files_of(root / "agents") == before


async def input_node(store: ProjectStore, toolset: AssistantToolset) -> str:
    """An Input node on files/notes.md; gives its id."""
    await store.apply(WriteFile(project="demo", path="files/notes.md", text="x"), USER)
    return payload(await call(toolset, "add_node", type="input", path="files/notes.md"))["node_id"]


async def test_update_node_needs_the_exact_name_of_the_agent(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    node = await input_node(store, toolset)
    root = store.project_root("demo")
    for name in filter(None, ["EXTRACTOR", short_name(root / "agents/extractor")]):
        for path in (f"agents/{name}", f"agents/{name}/soul.md"):
            refused = await call(toolset, "update_node", node_id=node, path=path)
            assert refused.is_error and "another spelling" in refused.content
    assert read_canvas(root).node(node).path == "files/notes.md"


async def test_add_node_of_a_file_needs_the_exact_name_of_the_agent(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    (root / "agents/extractor/workspace/x.py").write_text("x", encoding="utf-8")
    for name in filter(None, ["EXTRACTOR", short_name(root / "agents/extractor")]):
        refused = await call(toolset, "add_node", type="input", path=f"agents/{name}/workspace/x.py")
        assert refused.is_error and "another spelling" in refused.content
    assert "script" not in [node.type for node in read_canvas(root).nodes]


async def test_remove_node_folds_the_first_folder_of_the_path(world, monkeypatch, tmp_path):
    store, _, runs, toolset = world
    await agent_with_stages(toolset, "extract")
    node = await input_node(store, toolset)
    set_node_path(store, node, "Agents/extractor/soul.md")
    await store.apply(UpdateAgentSettings(project="demo", agent="extractor", model="fake-agent"), USER)
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(write_script(tmp_path, [{"wait_for": "release"}])))
    await runs.start("demo", "extractor", USER)
    refused = await call(toolset, "remove_node", node_id=node, delete_backing=True)
    assert refused.is_error and "in progress" in refused.content
    assert (store.project_root("demo") / "agents/extractor/soul.md").is_file()
    (store.project_root("demo") / "agents/extractor/workspace/release").write_text("go")
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)


@pytest.mark.parametrize("path", ["notes", "agents"])
async def test_an_agent_node_off_its_folder_does_not_break_the_snapshot(world, path):
    """The prompt of each turn comes from the snapshot: an error here would
    fail every later turn."""
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    agent = next(n.id for n in read_canvas(root).nodes if n.type == "agent")
    set_node_path(store, agent, path)
    snapshot = toolset.snapshot()
    assert agent not in [entry["node_id"] for entry in snapshot["agents"].values()]
    assert path in [node["path"] for node in snapshot["nodes"]]
    assert not (await call(toolset, "get_canvas")).is_error


async def test_update_node_cannot_put_an_agent_node_off_its_folder(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset)
    agent = next(n.id for n in read_canvas(store.project_root("demo")).nodes if n.type == "agent")
    refused = await call(toolset, "update_node", node_id=agent, path="notes")
    assert refused.is_error and "'notes'" in refused.content
    assert toolset.snapshot()["agents"]["extractor"]["node_id"] == agent


async def test_a_hand_edit_that_puts_an_agent_node_off_its_folder_does_not_stop_the_turn(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset)
    agent = next(n.id for n in read_canvas(store.project_root("demo")).nodes if n.type == "agent")
    set_node_path(store, agent, "notes")
    assert not (await call(toolset, "get_canvas")).is_error
    refused = await call(toolset, "update_node", node_id=agent, model="gpt")
    assert refused.is_error and "'notes'" in refused.content
    payload(await call(toolset, "update_node", node_id=agent, path="agents/extractor"))
    assert toolset.snapshot()["agents"]["extractor"]["node_id"] == agent


async def held_stage(store: ProjectStore, toolset: AssistantToolset) -> tuple[Path, list[str]]:
    """A stage with two scripts of the user, and what `agents/` holds."""
    await agent_with_stages(toolset, "extract")
    await store.apply(WriteFile(project="demo", path=f"{WORKFLOW}/10-extract/scripts/a.py", text="a"), USER)
    await store.apply(WriteFile(project="demo", path=f"{WORKFLOW}/10-extract/scripts/b.py", text="b"), USER)
    root = store.project_root("demo")
    return root / WORKFLOW / "10-extract", files_of(root / "agents")


async def test_a_held_file_is_a_tool_result_with_a_true_entry_that_undo_restores(world):
    """Windows refuses to delete a file that a program holds open, and the
    removal stops there. The turn gets a message that names the file, the
    entry holds what really went, and undo restores it."""
    store, _, _, toolset = world
    stage, before = await held_stage(store, toolset)
    prefix = f"{WORKFLOW}/10-extract"

    with (stage / "scripts/b.py").open("rb"):
        result = await call(toolset, "delete_stage", agent="extractor", folder="10-extract")

    assert result.is_error and f"{prefix}/scripts/b.py" in result.content
    assert "that path" not in result.content
    assert "DeleteStage" not in [change.command for change in toolset_changes(toolset)]
    assert not (stage / "scripts/a.py").exists()
    assert (stage / "scripts/b.py").read_text(encoding="utf-8") == "b"
    entry = store.history("demo").entries[-1]
    assert entry.command == "DeleteStage" and entry.failed and entry.reversible
    recorded = {op.path for op in entry.files}
    assert f"{prefix}/scripts/a.py" in recorded
    assert not any((store.project_root("demo") / path).exists() for path in recorded)

    await store.undo("demo", USER)
    assert files_of(store.project_root("demo") / "agents") == before
    assert (stage / "scripts/a.py").read_text(encoding="utf-8") == "a"


async def test_delete_backing_of_a_held_stage_has_the_same_true_entry(world):
    store, _, _, toolset = world
    stage, before = await held_stage(store, toolset)
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "stage")

    with (stage / "scripts/b.py").open("rb"):
        result = await call(toolset, "remove_node", node_id=node.id, delete_backing=True)

    assert result.is_error, result.content
    assert not (stage / "scripts/a.py").exists()
    await store.undo("demo", USER)
    assert files_of(store.project_root("demo") / "agents") == before


async def test_a_file_that_cannot_be_read_leaves_the_folder_and_no_entry(world):
    """The capture stops at the file, before anything leaves the disk. An
    entry here would say that files went, and it would block undo."""
    store, _, _, toolset = world
    stage, before = await held_stage(store, toolset)
    entries = len(store.history("demo").entries)

    with held_exclusively(stage / "scripts/b.py"):
        result = await call(toolset, "delete_stage", agent="extractor", folder="10-extract")

    assert result.is_error and f"{WORKFLOW}/10-extract/scripts/b.py" in result.content
    assert "Part of" not in result.content
    assert files_of(store.project_root("demo") / "agents") == before
    assert len(store.history("demo").entries) == entries
    await store.undo("demo", USER)
    assert not (stage / "scripts/b.py").exists()


async def test_a_held_file_above_the_cap_leaves_a_delete_that_undo_restores(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    await store.apply(WriteFile(project="demo", path=f"{WORKFLOW}/10-extract/scripts/a.py", text="a"), USER)
    stage = store.project_root("demo") / WORKFLOW / "10-extract"
    sized_file(stage / "scripts/b.bin", store.defaults.history_blob_cap_bytes + 1)

    with (stage / "scripts/b.bin").open("rb"), pytest.raises(PermissionError):
        await store.apply(DeleteStage(project="demo", agent="extractor", folder="10-extract"), USER)

    assert not (stage / "scripts/a.py").exists()
    entry = store.history("demo").entries[-1]
    assert entry.failed and entry.reversible
    await store.undo("demo", USER)
    assert (stage / "scripts/a.py").read_text(encoding="utf-8") == "a"


async def test_the_error_of_a_partial_delete_says_that_part_went_and_undo_restores_it(world):
    store, _, _, toolset = world
    stage, _ = await held_stage(store, toolset)
    with (stage / "scripts/b.py").open("rb"):
        result = await call(toolset, "delete_stage", agent="extractor", folder="10-extract")
    assert result.is_error
    assert "Part of the folder went" in result.content
    assert "Undoing this turn restores it" in result.content


async def test_the_error_of_a_partial_delete_says_when_undo_cannot_restore_it(world):
    """A file above the cap went, so the entry cannot be undone."""
    store, _, _, toolset = world
    stage, _ = await held_stage(store, toolset)
    sized_file(stage / "scripts/a.bin", store.defaults.history_blob_cap_bytes + 1)
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "stage")
    with (stage / "scripts/b.py").open("rb"):
        result = await call(toolset, "remove_node", node_id=node.id, delete_backing=True)
    assert result.is_error
    assert "Part of the folder went" in result.content
    assert "Undo cannot restore it" in result.content and "a.bin" in result.content


async def test_delete_stage_refuses_a_file_above_the_history_cap(world):
    """Undo could not restore the file, so the tool deletes nothing. The
    refusal names the file and its size, and the way out."""
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    size = store.defaults.history_blob_cap_bytes + 1
    sized_file(root / WORKFLOW / "10-extract/scripts/data.bin", size)
    before = files_of(root / "agents")
    entries = len(store.history("demo").entries)

    result = await call(toolset, "delete_stage", agent="extractor", folder="10-extract")

    assert result.is_error
    assert f"{WORKFLOW}/10-extract/scripts/data.bin" in result.content
    assert f"{size:,} bytes" in result.content
    assert "delete the folder by hand" in result.content
    assert files_of(root / "agents") == before
    assert len(store.history("demo").entries) == entries
    assert "DeleteStage" not in [change.command for change in toolset_changes(toolset)]


async def test_a_file_at_the_history_cap_does_not_refuse_delete_stage(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    data = store.project_root("demo") / WORKFLOW / "10-extract/scripts/data.bin"
    sized_file(data, store.defaults.history_blob_cap_bytes)
    payload(await call(toolset, "delete_stage", agent="extractor", folder="10-extract"))
    assert store.history("demo").entries[-1].reversible
    await store.undo("demo", USER)
    assert data.stat().st_size == store.defaults.history_blob_cap_bytes


async def test_the_ui_delete_of_a_stage_keeps_its_behavior_above_the_cap(world):
    """The delete of a stage row is the user's own act: it goes through, and
    its entry says that it cannot be undone."""
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    sized_file(root / WORKFLOW / "10-extract/scripts/data.bin", store.defaults.history_blob_cap_bytes + 1)
    await store.apply(DeleteStage(project="demo", agent="extractor", folder="10-extract"), USER)
    assert store.stage_folders("demo", "extractor") == []
    entry = store.history("demo").entries[-1]
    assert not entry.reversible and "above the history cap" in entry.reason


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
    assert agent["stages_error"] is None


async def test_a_stray_folder_hides_no_stage_and_get_canvas_names_it(world):
    """A folder with no stage number stops every run of the agent. The
    numbered folders stay in the lists, and the error tells what is wrong."""
    store, _, runs, toolset = world
    nodes = await agent_with_stages(toolset, "extract", "verify")
    (store.project_root("demo") / WORKFLOW / "notes").mkdir()
    payload(await call(toolset, "remove_node", node_id=nodes["20-verify"]))

    agent = payload(await call(toolset, "get_canvas"))["agents"]["extractor"]

    assert agent["stages"] == ["10-extract", "20-verify"]
    assert agent["stages_not_on_canvas"] == ["20-verify"]
    assert "'notes'" in agent["stages_error"] and "No run can start" in agent["stages_error"]
    with pytest.raises(PathError, match="'notes' is not a numbered stage folder"):
        await runs.start("demo", "extractor", USER)


async def test_get_canvas_names_the_folder_of_another_spelling(world):
    """An agent folder renamed in case only, outside the app."""
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    root = store.project_root("demo")
    (root / "agents/extractor").rename(root / "agents/Extractor")
    canvas = payload(await call(toolset, "get_canvas"))
    assert canvas["agents"]["extractor"]["stages"] == []
    assert "'Extractor'" in canvas["agents"]["extractor"]["stages_error"]
    assert canvas["agents_not_on_canvas"] == ["Extractor"]


async def test_get_canvas_says_when_an_agent_has_no_workflow(world):
    store, _, _, toolset = world
    await agent_with_stages(toolset)
    confined.rmtree(store.project_root("demo"), WORKFLOW)
    agent = payload(await call(toolset, "get_canvas"))["agents"]["extractor"]
    assert agent["stages"] == [] and agent["stages_not_on_canvas"] == []
    assert "no workflow" in agent["stages_error"]


async def test_remove_node_with_a_stray_folder_still_says_that_the_stage_stays(world):
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract")
    (store.project_root("demo") / WORKFLOW / "notes").mkdir()
    out = payload(await call(toolset, "remove_node", node_id=nodes["10-extract"]))
    assert out["stage_still_runs"] is True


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


async def test_remove_node_folds_the_case_and_get_canvas_does_not(world):
    """NTFS finds a node whose case differs from its folder, so the folder
    stays and the stage still runs. get_canvas compares the text, as the view
    of the UI does: that node shows missing, and the folder has no node."""
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract")
    set_node_path(store, nodes["10-extract"], f"{WORKFLOW}/10-EXTRACT")
    canvas = payload(await call(toolset, "get_canvas"))
    assert canvas["agents"]["extractor"]["stages_not_on_canvas"] == ["10-extract"]
    assert next(n for n in canvas["nodes"] if n["id"] == nodes["10-extract"])["status"] == "missing"
    out = payload(await call(toolset, "remove_node", node_id=nodes["10-extract"]))
    assert out["stage_still_runs"] is True


async def test_remove_node_folds_the_case_of_the_agent_too(world):
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract")
    set_node_path(store, nodes["10-extract"], "agents/EXTRACTOR/workflow/10-extract")
    out = payload(await call(toolset, "remove_node", node_id=nodes["10-extract"]))
    assert out["stage_still_runs"] is True


async def test_get_canvas_lists_an_agent_folder_with_no_node(world):
    """BUG-052: `start-run` accepts such an agent by name."""
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    (store.project_root("demo") / "agents/copied").mkdir()
    canvas = payload(await call(toolset, "get_canvas"))
    assert canvas["agents_not_on_canvas"] == ["copied"]
    assert list(canvas["agents"]) == ["extractor"]


async def test_get_canvas_and_the_view_say_the_same(world):
    """One source: the view of the UI and the tool of the Assistant."""
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract", "verify")
    payload(await call(toolset, "remove_node", node_id=nodes["20-verify"]))
    (store.project_root("demo") / WORKFLOW / "notes").mkdir()
    agent = payload(await call(toolset, "get_canvas"))["agents"]["extractor"]
    view = next(n for n in store.get_project("demo").canvas.nodes if n.type == "agent")
    assert agent["stages_not_on_canvas"] == view.stages_not_on_canvas == ["20-verify"]
    assert agent["stages_error"] == view.stages_error
    assert view.stages_error == (
        "No run can start: the workflow of 'extractor' holds folders with no stage number "
        "('notes'). Rename them like 30-name, or remove them."
    )


async def test_an_agent_node_on_a_file_of_its_folder_has_no_stages_in_the_snapshot(world):
    """A hand edit of canvas.json: the node is off its folder."""
    store, _, _, toolset = world
    await agent_with_stages(toolset, "extract")
    canvas = payload(await call(toolset, "get_canvas"))
    set_node_path(store, canvas["agents"]["extractor"]["node_id"], "agents/extractor/soul.md")
    assert payload(await call(toolset, "get_canvas"))["agents"] == {}


async def test_a_name_the_app_cannot_use_does_not_break_get_canvas_or_slip_into_a_run(world):
    """A real folder with a lone surrogate in its name. No list holds the
    name; `stages_error` says that the folder is there."""
    store, _, runs, toolset = world
    await agent_with_stages(toolset, "extract")
    os.mkdir(store.project_root("demo") / WORKFLOW / "20-bad\ud800")
    json.dumps(payload(await call(toolset, "get_canvas")), ensure_ascii=False).encode("utf-8")
    agent = payload(await call(toolset, "get_canvas"))["agents"]["extractor"]
    assert agent["stages"] == ["10-extract"]
    assert agent["stages_not_on_canvas"] == []
    assert "cannot use" in agent["stages_error"] and "No run can start" in agent["stages_error"]
    with pytest.raises(PathError, match="the app cannot use this name") as exc:
        await runs.start("demo", "extractor", USER)
    assert exc.value.code == "invalid_name"
    assert not (store.project_root("demo") / "agents/extractor/runs").exists() or not list(
        (store.project_root("demo") / "agents/extractor/runs").iterdir()
    )


async def test_update_node_repairs_an_agent_node_off_its_folder_with_its_stages(world):
    """BUG-053: the Assistant repairs it alone, with one call."""
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract")
    script = payload(await call(toolset, "add_node", type="script", agent="extractor", name="tool"))
    canvas = payload(await call(toolset, "get_canvas"))
    agent = canvas["agents"]["extractor"]["node_id"]
    set_node_path(store, agent, "files")
    payload(await call(toolset, "update_node", node_id=agent, path="agents/extractor"))
    canvas = payload(await call(toolset, "get_canvas"))
    assert canvas["agents"]["extractor"]["stages_not_on_canvas"] == []
    after = read_canvas(store.project_root("demo"))
    assert after.node(nodes["10-extract"]).path == f"{WORKFLOW}/10-extract"
    assert after.node(script["node_id"]).path == "agents/extractor/workspace/tool.py"


async def test_remove_node_of_a_stage_node_with_a_one_part_path_is_no_crash(world):
    """A hand edit of canvas.json. The removal happens, and the tool answers."""
    store, _, _, toolset = world
    nodes = await agent_with_stages(toolset, "extract")
    set_node_path(store, nodes["10-extract"], "10-extract")
    out = payload(await call(toolset, "remove_node", node_id=nodes["10-extract"]))
    assert out == {"ok": True, "node_id": nodes["10-extract"], "deleted_files": False}


async def test_remove_node_of_an_input_says_nothing_about_a_stage(world):
    store, _, _, toolset = world
    await store.apply(WriteFile(project="demo", path="files/notes.md", text="n\n"), USER)
    placed = payload(await call(toolset, "add_node", type="input", path="files/notes.md"))
    assert placed["type"] == "input"
    out = payload(await call(toolset, "remove_node", node_id=placed["node_id"]))
    assert out == {"ok": True, "node_id": placed["node_id"], "deleted_files": False}
