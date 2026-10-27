"""One stage attempt through Copilot (copilot-local design §8.2), against the
fake Copilot and a real `wocai` command. The projects root has a space and
non-ASCII letters in its name, and so has the wired input (Review Focus 3).
No test calls the real Copilot."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.copilot_helpers import (
    VENV_SCRIPTS,
    WOCAI_EXE,
    call_server,
    fail_stage,
    fake_command,
    finish_stage,
    say,
    shell,
    write,
    write_script,
)
from wocai.copilot.events import CopilotEvent
from wocai.copilot.runner import CopilotRunner
from wocai.copilot.stage import (
    Deliverable,
    Manifest,
    PreviousAttempt,
    StageToolset,
    event_log,
    run_copilot_stage,
    stage_prompt,
)
from wocai.copilot.tokens import TokenRegistry
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    CreateStage,
    ImportedFile,
    ImportFiles,
)
from wocai.store.store import ProjectStore
from wocai.tooltypes import ToolCall

USER = Author()
RUN_ID = "20261027-120000"
RUN_REL = f"agents/x/runs/{RUN_ID}"
INPUT = "files/raport ştiinţific.pdf"


class World:
    def __init__(self, tmp_path: Path, store: ProjectStore, tokens: TokenRegistry, url: str) -> None:
        self.tmp_path = tmp_path
        self.store = store
        self.tokens = tokens
        self.url = url
        self.root = store.project_root("demo")
        self.run_folder = self.root / RUN_REL
        self.workspace = self.root / "agents/x/workspace"
        self.author = Author(kind="agent_run", id=RUN_ID)


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "Ana Maria" / "Wocai ş"
    projects.mkdir(parents=True)
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="x"), USER)
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(path="raport ştiinţific.pdf", content=b"%PDF-1.4 not really")],
            place=Position(x=0, y=200),
        ),
        USER,
    )
    await store.apply(
        CreateRunFolder(project="demo", agent="x", run_id=RUN_ID), Author(kind="agent_run", id=RUN_ID)
    )
    tokens = TokenRegistry()
    with call_server(tokens) as url:
        yield World(tmp_path, store, tokens, url)


async def run(world: World, monkeypatch, actions, *, time_limit_s=60, prompt="Do the stage.\n",
              attempt=1, command=None, model=None):
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(write_script(world.tmp_path, actions)))
    events: list[CopilotEvent] = []

    async def on_event(event: CopilotEvent) -> None:
        events.append(event)

    outcome = await run_copilot_stage(
        runner=CopilotRunner(command=command or fake_command(), venv_scripts=VENV_SCRIPTS),
        tokens=world.tokens,
        base_url=world.url,
        store=world.store,
        project="demo",
        agent="x",
        run_id=RUN_ID,
        stage="10-x",
        attempt=attempt,
        reach=[INPUT],
        prompt=prompt,
        model=model,
        time_limit_s=time_limit_s,
        author=world.author,
        on_event=on_event,
    )
    return outcome, events


def outputs_text(events: list[CopilotEvent]) -> str:
    return "\n".join(event.text for event in events if event.kind == "output")


async def test_finish(world, monkeypatch):
    outcome, _ = await run(
        world, monkeypatch,
        [write("{run_dir}/out.md", "# Out\n"), *finish_stage("{run_dir}/out.md", report="Wrote out.md.")],
    )
    assert outcome.status == "finished", outcome.reason
    assert outcome.ended_by == "finish_stage"
    assert outcome.outputs == [f"{RUN_REL}/out.md"]
    assert outcome.report == "Wrote out.md."
    assert outcome.session_file == "10-x/copilot-session.md"
    assert (world.run_folder / "10-x/copilot-session.md").is_file()


async def test_a_project_relative_output_is_accepted_too(world, monkeypatch):
    outcome, _ = await run(
        world, monkeypatch,
        [write("{run_dir}/out.md", "# Out\n"), *finish_stage(f"{RUN_REL}/out.md")],
    )
    assert outcome.status == "finished", outcome.reason
    assert outcome.outputs == [f"{RUN_REL}/out.md"]


async def test_finish_missing_output_then_fixed(world, monkeypatch):
    outcome, events = await run(
        world, monkeypatch,
        [
            *finish_stage("{run_dir}/out.md", report="First try."),
            write("{run_dir}/out.md", "# Out\n"),
            *finish_stage("{run_dir}/out.md", report="Second try."),
        ],
    )
    assert outcome.status == "finished", outcome.reason
    assert outcome.report == "Second try."
    # The CLI printed the refusal of the first call, so Copilot could read it.
    assert "is not on disk" in outputs_text(events)


async def test_fail(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, fail_stage("read the input", "a readable input"))
    assert outcome.status == "failed"
    assert outcome.ended_by == "fail_stage"
    assert "read the input" in outcome.reason and "a readable input" in outcome.reason
    assert outcome.outputs == []


async def test_a_second_result_is_refused(world, monkeypatch):
    outcome, events = await run(
        world, monkeypatch,
        [write("{run_dir}/out.md", "x"), *finish_stage("{run_dir}/out.md"), *fail_stage("a", "b")],
    )
    assert outcome.status == "finished"
    assert "The stage already has a result." in outputs_text(events)


async def test_no_result(world, monkeypatch):
    """Review Focus 1: Copilot answers in prose and exits 0."""
    outcome, _ = await run(world, monkeypatch, [say("All done!")])
    assert outcome.status == "failed"
    assert outcome.ended_by == "no_result"
    assert "wocai finish-stage" in outcome.reason
    assert "All done!" in outcome.reason


async def test_no_result_cuts_a_long_last_message(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [say("x" * 1000)])
    assert outcome.ended_by == "no_result"
    assert "x" * 300 in outcome.reason
    assert "x" * 301 not in outcome.reason


async def test_no_result_with_no_message(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [])
    assert outcome.ended_by == "no_result"
    assert "gave no message" in outcome.reason


async def test_copilot_error(world, monkeypatch):
    """Review Focus 4: not logged in, exit 1, the text on stderr."""
    outcome, _ = await run(world, monkeypatch, [{"stderr": "Error: not logged in"}, {"exit": 1}])
    assert outcome.status == "failed"
    assert outcome.ended_by == "copilot_error"
    assert outcome.reason == "Error: not logged in"


async def test_copilot_error_with_no_stderr_names_the_exit_code(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [{"exit": 4}])
    assert outcome.ended_by == "copilot_error"
    assert outcome.reason == "Copilot CLI exited with code 4."


async def test_copilot_not_installed_is_a_copilot_error(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [], command=("wocai-no-such-copilot",))
    assert outcome.status == "failed"
    assert outcome.ended_by == "copilot_error"
    assert "was not found" in outcome.reason
    assert world.tokens.live_count() == 0


async def test_time_limit(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [{"sleep": 60}], time_limit_s=2)
    assert outcome.status == "failed"
    assert outcome.ended_by == "time_limit"
    assert outcome.reason == "The stage passed its time limit of 2 s."


async def test_token_dead_after(world, monkeypatch):
    """Review Focus 2. A background shell of Copilot cannot outlive the stage:
    the runner ends the whole process tree (its Job Object), so the fake
    keeps the environment of its `wocai` calls in a file, and the test makes
    the late call with it after the stage ended. The token is dead: exit 3,
    and nothing is recorded."""
    keep = (
        "import json, os; json.dump({k: os.environ[k] for k in ('WOCAI_URL', 'WOCAI_TOKEN', "
        "'WOCAI_PROJECT')}, open('wocai-env.json', 'w'))"
    )
    outcome, _ = await run(
        world, monkeypatch, [write("{run_dir}/out.md", "x"), shell("python", "-c", keep)]
    )
    assert outcome.ended_by == "no_result"
    kept = json.loads((world.workspace / "wocai-env.json").read_text(encoding="utf-8"))
    assert kept["WOCAI_URL"] == world.url
    assert kept["WOCAI_PROJECT"] == "demo"
    late = subprocess.run(
        [str(WOCAI_EXE), "finish-stage", "--outputs", f"{RUN_REL}/out.md", "--report", "Late."],
        env={**os.environ, **kept},
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    assert late.returncode == 3, late.stderr
    assert "ended" in late.stderr
    assert world.tokens.live_count() == 0


async def test_prompt_file_saved(world, monkeypatch):
    prompt = stage_prompt(
        soul="I am the counter of rows.",
        rules="Count the rows of the input.",
        agent="x",
        stage_folder="10-x",
        position=(1, 1),
        run_folder=str(world.run_folder),
        manifest=Manifest(inputs=(str(world.root / INPUT),)),
        previous=None,
    )
    await run(world, monkeypatch, [say("hi")], prompt=prompt)
    saved = world.store.read_file("demo", f"{RUN_REL}/10-x/prompt.md").text
    assert "I am the counter of rows." in saved
    assert "Count the rows of the input." in saved
    assert "wocai finish-stage" in saved
    assert str(world.root / INPUT) in saved


async def test_a_later_attempt_keeps_the_files_of_the_first(world, monkeypatch):
    await run(world, monkeypatch, [say("one")], prompt="First prompt.\n")
    outcome, _ = await run(world, monkeypatch, [say("two")], prompt="Second prompt.\n", attempt=2)
    assert world.store.read_file("demo", f"{RUN_REL}/10-x/prompt.md").text == "First prompt.\n"
    assert world.store.read_file("demo", f"{RUN_REL}/10-x/prompt-2.md").text == "Second prompt.\n"
    assert (world.run_folder / "10-x/copilot-session.md").is_file()
    assert outcome.session_file == "10-x/copilot-session-2.md"


def flags(world: World, flag: str) -> list[str]:
    """The values of `flag` in the command line that the fake Copilot got."""
    argv = json.loads((world.run_folder / "10-x" / "argv.json").read_text(encoding="utf-8"))
    return [value for name, value in zip(argv, argv[1:]) if name == flag]


async def test_args_add_dirs(world, monkeypatch):
    await run(world, monkeypatch, [], model="gpt-test")
    scripts = world.root / "agents/x/workflow/10-x/scripts"
    assert flags(world, "--add-dir") == [
        str(world.workspace), str(world.run_folder), str(scripts), str(world.root / "files")
    ]
    assert flags(world, "--share") == [str(world.run_folder / "10-x/copilot-session.md")]
    assert flags(world, "--model") == ["gpt-test"]


async def test_the_deny_rules_are_absolute_and_hold_the_attached_scripts(world, monkeypatch):
    await run(world, monkeypatch, [])
    denied = flags(world, "--deny-tool")
    assert denied == [
        f"write({world.root / 'canvas.json'})",
        f"write({world.root / 'history'})",
        f"write({world.root / 'agents/x/agent.json'})",
        f"write({world.root / 'agents/x/workflow/10-x/scripts'})",
    ]
    assert all(Path(rule[len("write("):-1]).is_absolute() for rule in denied)


async def test_a_stage_with_no_scripts_folder_gets_no_scripts_dir_and_no_rule_for_it(world, monkeypatch):
    shutil.rmtree(world.root / "agents/x/workflow/10-x/scripts")
    await run(world, monkeypatch, [])
    assert flags(world, "--add-dir") == [str(world.workspace), str(world.run_folder), str(world.root / "files")]
    assert flags(world, "--deny-tool") == [
        f"write({world.root / 'canvas.json'})",
        f"write({world.root / 'history'})",
        f"write({world.root / 'agents/x/agent.json'})",
    ]


async def test_the_events_reach_the_caller(world, monkeypatch):
    _, events = await run(world, monkeypatch, [say("Reading the input."), shell("python", "-c", "print('hi')")])
    assert [event.kind for event in events] == ["message", "output"]
    assert events[1].text.strip() == "hi"


# -- the toolset, called directly ------------------------------------------


def toolset(world: World) -> StageToolset:
    return StageToolset(store=world.store, project="demo", agent="x", run_id=RUN_ID)


async def call(tools: StageToolset, name: str, **arguments):
    return await tools.dispatch(ToolCall(id="t", name=name, arguments=json.dumps(arguments)))


def test_the_toolset_has_the_two_stage_tools(world):
    specs = {spec.name: spec for spec in toolset(world).specs()}
    assert set(specs) == {"finish_stage", "fail_stage"}
    assert specs["finish_stage"].parameters["properties"]["outputs"]["type"] == "array"
    assert specs["finish_stage"].parameters["required"] == ["report"]
    assert set(specs["fail_stage"].parameters["required"]) == {"tried", "needed"}


@pytest.mark.parametrize(
    "outputs, refusal",
    [
        ([INPUT], "is not in this run's folder"),
        ([f"{RUN_REL}/../other/out.md"], "is not in this run's folder"),
        ([f"{RUN_REL}/missing.md"], "is not on disk"),
    ],
)
async def test_finish_stage_refuses_outputs(world, outputs, refusal):
    tools = toolset(world)
    result = await call(tools, "finish_stage", outputs=outputs, report="Done.")
    assert result.is_error
    assert refusal in result.content
    assert tools.result is None


async def test_finish_stage_with_no_outputs_finishes(world):
    """As the agents' finish_stage before (design §7): a stage may make no
    file. An empty list and no `outputs` at all are the same."""
    for arguments in ({"outputs": []}, {}):
        tools = toolset(world)
        result = await call(tools, "finish_stage", report="Nothing to write.", **arguments)
        assert not result.is_error, result.content
        assert tools.result.status == "finished" and tools.result.outputs == []


async def test_finish_stage_with_no_outputs_through_the_command(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, finish_stage(report="Checked; no file to make."))
    assert outcome.status == "finished", outcome.reason
    assert outcome.outputs == [] and outcome.report == "Checked; no file to make."


async def test_finish_stage_needs_a_report(world):
    (world.run_folder / "out.md").write_text("x", encoding="utf-8")
    tools = toolset(world)
    result = await call(tools, "finish_stage", outputs=[f"{RUN_REL}/out.md"], report="  ")
    assert result.is_error and "report" in result.content
    assert tools.result is None


async def test_finish_stage_keeps_an_absolute_output_as_a_project_path(world):
    (world.run_folder / "out.md").write_text("x", encoding="utf-8")
    tools = toolset(world)
    result = await call(tools, "finish_stage", outputs=[str(world.run_folder / "out.md")], report="Done.")
    assert not result.is_error, result.content
    assert tools.result.status == "finished"
    assert tools.result.outputs == [f"{RUN_REL}/out.md"]


async def test_an_absolute_path_outside_the_project_is_refused(world, tmp_path):
    outside = tmp_path / "out.md"
    outside.write_text("x", encoding="utf-8")
    result = await call(toolset(world), "finish_stage", outputs=[str(outside)], report="Done.")
    assert result.is_error
    assert "is not in this run's folder" in result.content


async def test_fail_stage_needs_both_texts(world):
    tools = toolset(world)
    result = await call(tools, "fail_stage", tried="something")
    assert result.is_error and "needed" in result.content
    assert tools.result is None


# -- the prompt and the log ------------------------------------------------


def test_the_prompt_has_the_manifest_the_deliverables_and_how_to_finish():
    prompt = stage_prompt(
        soul="Soul text.",
        rules="Rules text.",
        agent="x",
        stage_folder="20-report",
        position=(2, 3),
        run_folder="D:\\Ana Maria\\run",
        manifest=Manifest(
            deliverables=(Deliverable(name="report.md", description="The report."),),
            inputs=("D:\\Ana Maria\\files\\raport ştiinţific.pdf",),
            prior_outputs=("D:\\Ana Maria\\run\\10-items.csv",),
            stage_scripts=("D:\\Ana Maria\\scripts\\count.py",),
        ),
        previous=None,
    )
    assert "stage 2 of 3" in prompt
    assert "D:\\Ana Maria\\files\\raport ştiinţific.pdf" in prompt
    assert "D:\\Ana Maria\\run\\10-items.csv" in prompt
    assert "D:\\Ana Maria\\run\\report.md — The report." in prompt
    assert "wocai finish-stage --outputs" in prompt
    assert "wocai fail-stage --tried" in prompt
    assert "Do not stop before one of the two commands succeeded." in prompt
    assert "UTF-16" in prompt
    assert "This is attempt" not in prompt


def test_a_resumed_stage_is_told_how_the_last_attempt_ended():
    prompt = stage_prompt(
        soul="", rules="", agent="x", stage_folder="10-x", position=(1, 1), run_folder="R",
        manifest=Manifest(),
        previous=PreviousAttempt(attempt=1, ended_by="no_result", reason="It stopped early."),
    )
    assert "This is attempt 2 at this stage." in prompt
    assert "It stopped early." in prompt
    assert "without wocai finish-stage" in prompt


def test_a_stage_run_says_so_and_names_the_source():
    prompt = stage_prompt(
        soul="", rules="", agent="x", stage_folder="20-x", position=(2, 2), run_folder="R",
        manifest=Manifest(stage_run=True, prior_source="20261001-000000"),
        previous=None,
    )
    assert "This is a stage run" in prompt
    assert "copied from run 20261001-000000" in prompt


@pytest.mark.parametrize(
    "event, kind, detail",
    [
        (CopilotEvent(kind="message", text="Reading."), "message", "10-x Reading."),
        (CopilotEvent(kind="final", text="Done."), "message", "10-x Done."),
        (CopilotEvent(kind="tool", text="shell", detail='{"command": "ls"}'), "tool", '10-x shell {"command": "ls"}'),
        (CopilotEvent(kind="output", text="a\nb", detail="shell"), "output", "10-x shell: a\nb"),
        (CopilotEvent(kind="raw", text="not json"), "raw", "10-x not json"),
        (CopilotEvent(kind="error", text="Bad flag"), "error", "10-x Bad flag"),
    ],
)
def test_each_event_has_its_log_kind(event, kind, detail):
    assert event_log("10-x", event) == (kind, detail)


def test_a_long_event_is_cut_in_the_log():
    kind, detail = event_log("10-x", CopilotEvent(kind="output", text="y" * 10_000))
    assert len(detail) < 4_200
    assert detail.endswith("(6000 more characters)")
