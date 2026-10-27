import asyncio
import os
import json
from pathlib import Path

import pytest

from tests.copilot_helpers import call_server, fail_stage, finish_stage, queue_runs, write
from tests.local_runs import run_manager
from wocai.assistant.tools import AssistantToolset
from wocai.copilot.tokens import TokenRegistry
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
from wocai.store.config import ConfigStore
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore
from wocai.tooltypes import ToolCall

USER = Author()
TURN = Author(kind="assistant", id="20260916-120000")


REPORTED = [write("{run_dir}/report.md", "# r\n"), *finish_stage("{run_dir}/report.md", report="Wrote the report.")]
"""The one stage of the agent, as the fake Copilot does it."""


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake-agent"), USER
    )
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "report.md"}]), USER
    )

    script = tmp_path / "fake-copilot-runs.json"
    script.write_text('{"runs": []}', encoding="utf-8")
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(script))
    tokens = TokenRegistry()

    def make(*stages: list[dict]) -> tuple[RunManager, AssistantToolset]:
        """A run manager and the toolset; each stage attempt of a run is the
        next list of `stages`, done by the fake Copilot."""
        queue_runs(script, list(stages))
        runs = run_manager(store=store, config=config, tokens=tokens, base_url=url)
        return runs, AssistantToolset(
            store=store, config=config, user_config=UserConfigStore(config), user="local",
            runs=runs,
            project="demo", author=TURN, redact=lambda text: text,
        )

    with call_server(tokens) as url:
        yield store, make


async def call(toolset, tool, **arguments):
    return await toolset.dispatch(ToolCall(id="c1", name=tool, arguments=json.dumps(arguments)))


def payload(result) -> dict:
    assert not result.is_error, result.content
    return json.loads(result.content)


async def test_write_and_read_anywhere_in_the_project(world):
    store, make = world
    _, toolset = make()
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
    _, toolset = make()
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
    _, toolset = make()
    result = await call(toolset, "write_file", path=path, text="x")
    assert result.is_error and any(hint in result.content for hint in ("runtime", "update_node"))
    assert toolset.changes == []


async def test_a_file_inside_a_run_folder_that_is_not_runtime_owned_is_writable(world):
    """The repair layer patches an agent's scratch script in the run folder."""
    store, make = world
    _, toolset = make()
    payload(await call(toolset, "write_file", path="agents/extractor/runs/r1/fix.py", text="print(1)\n"))
    assert (store.project_root("demo") / "agents/extractor/runs/r1/fix.py").is_file()


async def test_read_file_caps_from_the_front_or_the_tail(world):
    store, make = world
    _, toolset = make()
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
    _, toolset = make()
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
    runs, toolset = make(REPORTED)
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
    runs, toolset = make(fail_stage("read the input", "the input is empty"), REPORTED)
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
    _, toolset = make()
    missing = await call(toolset, "start_run", agent="ghost")
    assert missing.is_error and "ghost" in missing.content
    no_run = await call(toolset, "get_run_status", agent="extractor")
    assert no_run.is_error and "no runs" in no_run.content.lower()


async def test_wait_timeout_is_capped_and_returns_a_running_run(world):
    store, make = world
    runs, toolset = make([{"wait_for": "release"}, *REPORTED])
    started = payload(await call(toolset, "start_run", agent="extractor"))
    still = payload(await call(toolset, "wait_for_run", agent="extractor", run_id=started["run_id"], timeout_s=0))
    assert still["status"] == "running"
    (store.project_root("demo") / "agents/extractor/workspace/release").write_text("go")
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)


@pytest.mark.skipif(os.name != "posix", reason="names Windows cannot hold")
async def test_list_files_skips_names_the_app_cannot_use_and_says_so(world):
    store, make = world
    _, toolset = make()
    raw = os.fsencode(store.project_root("demo") / "files")
    os.makedirs(raw, exist_ok=True)
    with open(raw + b"/a:b", "wb") as handle:
        handle.write(b"odd")
    result = await call(toolset, "list_files", path="files")
    assert not result.is_error
    assert result.content == "files holds no usable name.\n(1 name hidden: the app cannot use it; rename it in VS Code)"
