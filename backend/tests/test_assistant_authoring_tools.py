import asyncio
import os
import json
import re
from pathlib import Path

import pytest

from tests.env_helpers import ready_env, run_managers
from tests.fake_llm import ScriptedModel, fail, finish, tool
from tests.worker_harness import worker_client
from wocai.assistant.tools import AssistantToolset
from wocai.models.types import ToolCall
from wocai.runtime.runs import RunManager
from wocai.runtime.tools import READ_CAP_CHARS
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    UpdateAgentSettings,
)
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore

USER = Author()
TURN = Author(kind="assistant", id="20260916-120000")


class OneModel:
    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


def with_run_folder(make_reply):
    def reply(messages):
        found = re.search(r"run folder for this run is (\S+)", messages[1].content or "")
        assert found
        return make_reply(found.group(1).rstrip("."))

    return reply


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(label="fake-agent", base_url="http://mock", model="fake-1", api_key="fake-api-key-1234567890")
    )
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake-agent", budgets={}), USER
    )
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "report.md"}]), USER
    )
    await ready_env(store, "demo")

    def make(model) -> tuple[RunManager, AssistantToolset]:
        runs, environments = run_managers(
            store=store,
            config=config,
            models=OneModel(model),
            executor=worker_client(),
        )
        return runs, AssistantToolset(
            store=store, config=config, user_config=UserConfigStore(config), user="local",
            runs=runs, environments=environments,
            project="demo", author=TURN, redact=lambda text: text,
        )

    return store, make


async def call(toolset, tool, **arguments):
    return await toolset.dispatch(ToolCall(id="c1", name=tool, arguments=json.dumps(arguments)))


def payload(result) -> dict:
    assert not result.is_error, result.content
    return json.loads(result.content)


async def test_write_and_read_anywhere_in_the_project(world):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    payload(await call(toolset, "write_file", path="agents/extractor/soul.md", text="# extractor\n"))
    payload(await call(toolset, "write_file", path="agents/extractor/workflow/10-extract/rules.md", text="# Stage 10\n"))
    payload(await call(toolset, "write_file", path="agents/extractor/workspace/notes.md", text="scratch"))
    assert (await call(toolset, "read_file", path="agents/extractor/soul.md")).content == "# extractor\n"
    listing = (await call(toolset, "list_files", path="agents/extractor")).content
    assert "agents/extractor/workspace/" in listing
    assert [c.command for c in toolset.changes] == ["WriteFile"] * 3
    assert toolset.changes[0].paths == ["agents/extractor/soul.md"]


@pytest.mark.parametrize(
    ("path", "hint"),
    [
        ("agents/extractor/runs/r1/run-report.md", "runtime"),
        ("agents/extractor/runs/r1/run.json", "runtime"),
        ("agents/extractor/runs/r1/run.log", "runtime"),
        ("agents/extractor/agent.json", "update_node"),
        ("canvas.json", "project store"),
        ("history/x", "project store"),
        ("assistant/transcript.md", "project store"),
        ("../outside.txt", "Illegal path segment"),
    ],
)
async def test_the_five_names_and_the_project_boundary_are_refused(world, path, hint):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    result = await call(toolset, "write_file", path=path, text="x")
    assert result.is_error and hint in result.content
    assert toolset.changes == []


@pytest.mark.parametrize(
    "path",
    ["agents/extractor/runs/r1/RUN-REPORT.MD", "Agents/extractor/Runs/r1/Run.json", "AGENTS/extractor/Agent.JSON"],
)
async def test_the_runtime_owned_check_folds_case_like_the_bind_mount(world, path):
    """Security M-2: on the Windows bind mount RUN-REPORT.MD is run-report.md."""
    store, make = world
    _, toolset = make(ScriptedModel([]))
    result = await call(toolset, "write_file", path=path, text="x")
    assert result.is_error and any(hint in result.content for hint in ("runtime", "update_node"))
    assert toolset.changes == []


async def test_a_file_inside_a_run_folder_that_is_not_runtime_owned_is_writable(world):
    """The repair layer patches an agent's scratch script in the run folder."""
    store, make = world
    _, toolset = make(ScriptedModel([]))
    payload(await call(toolset, "write_file", path="agents/extractor/runs/r1/fix.py", text="print(1)\n"))
    assert (store.project_root("demo") / "agents/extractor/runs/r1/fix.py").is_file()


@pytest.mark.parametrize(
    "path",
    [
        "environment/requirements.txt",
        "environment/logs/20260927-101500-sync.log",
        "Environment/Requirements.TXT",
    ],
)
async def test_write_file_refuses_the_pins_and_the_logs(world, path):
    """Phase 8C: Sync writes these; the Assistant edits requirements.in."""
    store, make = world
    _, toolset = make(ScriptedModel([]))
    result = await call(toolset, "write_file", path=path, text="x")
    assert result.is_error and "Sync" in result.content and "requirements.in" in result.content
    assert toolset.changes == []


async def test_write_file_may_edit_requirements_in(world):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    payload(await call(toolset, "write_file", path="environment/requirements.in", text="tinyprint\n"))
    assert (store.project_root("demo") / "environment/requirements.in").read_text() == "tinyprint\n"


async def test_read_file_caps_from_the_front_or_the_tail(world):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    big = "".join(f"line {i}\n" for i in range(20_000))
    assert len(big) > READ_CAP_CHARS
    payload(await call(toolset, "write_file", path="agents/extractor/workspace/big.log", text=big))
    head = (await call(toolset, "read_file", path="agents/extractor/workspace/big.log")).content
    assert head.startswith("line 0\n") and "[cut:" in head
    assert len(head) < READ_CAP_CHARS + 500
    tail = (await call(toolset, "read_file", path="agents/extractor/workspace/big.log", tail=True)).content
    body, note = tail.split("\n[cut:")
    assert body.endswith("line 19999\n")
    assert "For earlier lines, call read_file with offset=1" in note


async def test_read_file_shares_the_agents_line_window(world):
    """The Assistant's read_file is the agents' read_window with `tail`
    added (BUG-033): offset/limit read a part, by line."""
    store, make = world
    _, toolset = make(ScriptedModel([]))
    text = "".join(f"line {i}\n" for i in range(1, 11))
    payload(await call(toolset, "write_file", path="agents/extractor/workspace/ten.txt", text=text))
    part = (
        await call(toolset, "read_file", path="agents/extractor/workspace/ten.txt", offset=3, limit=2)
    ).content
    assert part.startswith("line 3\nline 4\n\n[cut:")
    assert "offset=5" in part
    both = await call(
        toolset, "read_file", path="agents/extractor/workspace/ten.txt", offset=3, tail=True
    )
    assert both.is_error and "not both" in both.content
    # L-5: the string "false" is not a boolean, and would have read as true.
    quoted = await call(toolset, "read_file", path="agents/extractor/workspace/ten.txt", tail="false")
    assert quoted.is_error and "'tail' must be true or false" in quoted.content


async def test_start_wait_and_status_round_trip(world):
    store, make = world
    model = ScriptedModel(
        [
            with_run_folder(lambda run: tool("write_file", path=f"{run}/report.md", text="# r\n")),
            with_run_folder(lambda run: finish([f"{run}/report.md"], "Wrote the report.")),
        ]
    )
    runs, toolset = make(model)
    started = payload(await call(toolset, "start_run", agent="extractor"))
    assert started["status"] == "running"
    assert toolset.changes[-1].command == "start_run"
    done = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=30))
    assert done["status"] == "finished"
    assert done["stages"] == [
        {"folder": "10-extract", "status": "finished", "reason": None,
         "outputs": [f"agents/extractor/runs/{started['run_id']}/report.md"]}
    ]
    assert done["report"] == f"agents/extractor/runs/{started['run_id']}/run-report.md"
    latest = payload(await call(toolset, "get_run_status", agent="extractor"))
    assert latest["run_id"] == started["run_id"] and latest["status"] == "finished"


async def test_a_failed_run_is_resumed_from_its_failed_stage(world):
    store, make = world
    model = ScriptedModel(
        [
            fail("read the input", "the input is empty"),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/report.md", text="ok")),
            with_run_folder(lambda run: finish([f"{run}/report.md"], "second try")),
        ]
    )
    runs, toolset = make(model)
    started = payload(await call(toolset, "start_run", agent="extractor"))
    failed = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=30))
    assert failed["status"] == "failed" and "the input is empty" in failed["stages"][0]["reason"]
    resumed = payload(await call(toolset, "resume_run", agent="extractor", run_id=started["run_id"]))
    assert resumed["run_id"] == started["run_id"]
    done = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=30))
    assert done["status"] == "finished"
    assert store.read_run("demo", "extractor", started["run_id"], live=set()).stages[0].attempts == 2


async def test_start_run_refusals_are_tool_errors(world):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    missing = await call(toolset, "start_run", agent="ghost")
    assert missing.is_error and "ghost" in missing.content
    no_run = await call(toolset, "get_run_status", agent="extractor")
    assert no_run.is_error and "no runs" in no_run.content.lower()


async def test_wait_timeout_is_capped_and_returns_a_running_run(world):
    store, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    runs, toolset = make(Held([finish([], "done")]))
    started = payload(await call(toolset, "start_run", agent="extractor"))
    still = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=0))
    assert still["status"] == "running"
    gate.set()
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)


@pytest.mark.skipif(os.name != "posix", reason="names Windows cannot hold")
async def test_list_files_skips_names_the_app_cannot_use_and_says_so(world):
    store, make = world
    _, toolset = make(ScriptedModel([]))
    raw = os.fsencode(store.project_root("demo") / "files")
    os.makedirs(raw, exist_ok=True)
    with open(raw + b"/a:b", "wb") as handle:
        handle.write(b"odd")
    result = await call(toolset, "list_files", path="files")
    assert not result.is_error
    assert result.content == "files holds no usable name.\n(1 name hidden: the app cannot use it; rename it in VS Code)"
