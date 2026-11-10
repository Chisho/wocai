"""One stage attempt through Copilot (copilot-local design §8.2), against the
fake Copilot and a real `wocai` command. The projects root has a space and
non-ASCII letters in its name, and so has the wired input (Review Focus 3).
No test calls the real Copilot."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from tests.copilot_helpers import (
    VENV_SCRIPTS,
    WOCAI_EXE,
    fail_stage,
    fake_command,
    finish_stage,
    say,
    shell,
    write,
    write_script,
    attempt_folders,
)
from wocai.copilot.events import CopilotEvent, event_log
from wocai.copilot.runner import SANDBOX_FLAGS, CopilotRunner
from wocai.copilot import sandbox as sandbox_module
from wocai.copilot.sandbox import fixed_roots
from wocai.copilot.stage import (
    Deliverable,
    Manifest,
    PreviousAttempt,
    StageToolset,
    run_copilot_stage,
    stage_prompt,
)
from wocai.store.attempts import AttemptStore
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


def make_run_records(run_folder: Path) -> None:
    """The records that the runtime writes before a stage starts. In
    sandbox mode they are read-only paths of the lists, and each path of
    the lists must exist."""
    for name in ("run.json", "run-report.md", "run.log"):
        (run_folder / name).write_text("", encoding="utf-8")


class World:
    def __init__(self, tmp_path: Path, store: ProjectStore) -> None:
        self.tmp_path = tmp_path
        self.store = store
        self.attempts = AttemptStore(tmp_path / "config")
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
    world = World(tmp_path, store)
    make_run_records(world.run_folder)
    return world


async def run(world: World, monkeypatch, actions, *, time_limit_s=60, prompt="Do the stage.\n",
              attempt=1, command=None, model=None, sandbox=True, reach=(INPUT,), finished=(), produced=()):
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(write_script(world.tmp_path, actions)))
    events: list[CopilotEvent] = []

    async def on_event(event: CopilotEvent) -> None:
        events.append(event)

    outcome = await run_copilot_stage(
        runner=CopilotRunner(command=command or fake_command(), venv_scripts=VENV_SCRIPTS, sandbox=sandbox),
        attempts=world.attempts,
        store=world.store,
        project="demo",
        agent="x",
        run_id=RUN_ID,
        stage="10-x",
        attempt=attempt,
        reach=list(reach),
        finished=list(finished),
        produced=list(produced),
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
    assert attempt_folders(world.attempts) == []


async def test_time_limit(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [{"sleep": 60}], time_limit_s=2)
    assert outcome.status == "failed"
    assert outcome.ended_by == "time_limit"
    assert outcome.reason == "The stage passed its time limit of 2 s."


async def test_the_exchange_ends_with_the_attempt(world, monkeypatch):
    """Review Focus 2. A background shell of Copilot cannot outlive the stage:
    the runner ends the whole process tree (its Job Object), so the fake
    keeps the environment of its `wocai` calls in a file, and the test makes
    the late call with it after the stage ended. The calls folder is gone:
    exit 3, and nothing is recorded. The environment has no address and no
    token of the app."""
    keep = (
        "import json, os; json.dump({k: v for k, v in os.environ.items() if k.startswith('WOCAI_')}"
        ", open('wocai-env.json', 'w'))"
    )
    outcome, _ = await run(
        world, monkeypatch, [write("{run_dir}/out.md", "x"), shell("python", "-c", keep)]
    )
    assert outcome.ended_by == "no_result"
    kept = json.loads((world.workspace / "wocai-env.json").read_text(encoding="utf-8"))
    assert "WOCAI_URL" not in kept and "WOCAI_TOKEN" not in kept
    assert Path(kept["WOCAI_CALLS"]).parent.parent == world.attempts.root
    assert kept["WOCAI_PROJECT"] == "demo"
    late = subprocess.run(
        [str(WOCAI_EXE), "finish-stage", "--outputs", f"{RUN_REL}/out.md", "--report", "Late."],
        env={**os.environ, **kept},
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    assert late.returncode == 3, late.stderr
    assert "has ended" in late.stderr
    assert attempt_folders(world.attempts) == []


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
        attempt=1,
        sandbox=True,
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


FIXED = [str(path) for path in fixed_roots(VENV_SCRIPTS)]
"""The fixed roots at the head of each read-only list: the venv, the
package `wocai` and the base Python."""


def sandbox_record(world: World) -> dict:
    """What the fake got in sandbox mode (`sandbox.json` of the fake)."""
    return json.loads((world.run_folder / "10-x" / "sandbox.json").read_text(encoding="utf-8"))


def policy_lists(world: World) -> tuple[list[str], list[str]]:
    """(read-write, read-only) of the policy that the fake got."""
    filesystem = sandbox_record(world)["settings"]["sandbox"]["userPolicy"]["filesystem"]
    assert filesystem["deniedPaths"] == []
    return filesystem["readwritePaths"], filesystem["readonlyPaths"]


async def test_the_policy_of_a_stage_attempt(world, monkeypatch):
    """SPEC §5: the workspace and the run folder are read-write, with the
    attempt's calls and tmp; read-only are the fixed roots, the attached
    scripts, the input file (not its folder) and the run's records."""
    outcome, _ = await run(world, monkeypatch, [*finish_stage(report="Done.")])
    assert outcome.status == "finished", outcome.reason
    readwrite, readonly = policy_lists(world)
    assert readwrite[:2] == [str(world.workspace), str(world.run_folder)]
    calls, tmp = (Path(path) for path in readwrite[2:])
    assert (calls.name, tmp.name) == ("calls", "tmp")
    assert calls.parent == tmp.parent and calls.parent.parent == world.attempts.root
    assert readonly == [
        *FIXED,
        str(world.root / "agents/x/workflow/10-x/scripts"),
        str(world.root / INPUT),
        *(str(world.run_folder / name) for name in ("run-report.md", "run.json", "run.log")),
        str(world.run_folder / "10-x" / "prompt.md"),
    ]
    settings = sandbox_record(world)["settings"]
    assert settings["autoUpdate"] is False
    assert settings["sandbox"]["enabled"] is True
    assert settings["sandbox"]["addCurrentWorkingDirectory"] is False
    assert settings["sandbox"]["allowDevToolAccess"] is False
    assert settings["sandbox"]["allowBypass"] is False
    assert settings["sandbox"]["auth"] == {"git": False, "gh": False}
    assert settings["sandbox"]["userPolicy"]["network"] == {"allowOutbound": False, "allowLocalNetwork": False}


async def test_the_flags_of_a_sandboxed_stage(world, monkeypatch):
    await run(world, monkeypatch, [])
    argv = json.loads((world.run_folder / "10-x" / "argv.json").read_text(encoding="utf-8"))
    for flag in SANDBOX_FLAGS:
        assert flag in argv
    assert "--add-dir" not in argv and "--deny-tool" not in argv and "--no-sandbox" not in argv


async def test_the_environment_of_a_sandboxed_stage_is_short(world, monkeypatch):
    """Sandbox design §4.2: the short list, the attempt's home and tmp, no
    update. A token and a Copilot switch of the app do not come across."""
    monkeypatch.setenv("GH_TOKEN", "gho_not_a_real_token")
    monkeypatch.setenv("COPILOT_ENABLE_SOMETHING", "1")
    monkeypatch.setenv("GIT_DIR", str(world.tmp_path))
    await run(world, monkeypatch, [])
    env = sandbox_record(world)["env"]
    readwrite, _ = policy_lists(world)
    allowed = {
        *sandbox_module.PASSED_VARIABLES, "PATH", "VIRTUAL_ENV", "PYTHONUTF8", "PYTHONDONTWRITEBYTECODE", "PIP_NO_INDEX",
        "COPILOT_HOME", "TEMP", "TMP", "COPILOT_AUTO_UPDATE", "WOCAI_CALLS", "WOCAI_PROJECT",
    }
    assert set(env) <= allowed, set(env) - allowed
    assert env["TEMP"] == env["TMP"] == readwrite[3]
    assert env["WOCAI_CALLS"] == readwrite[2]
    assert Path(env["COPILOT_HOME"]).parent == Path(readwrite[2]).parent
    assert env["COPILOT_AUTO_UPDATE"] == "false"
    assert env["PATH"].split(os.pathsep)[0] == str(VENV_SCRIPTS)


async def test_the_home_gets_only_the_sign_in_keys(world, monkeypatch):
    """F3: config.json of the attempt's home has the two sign-in keys of the
    app's Copilot, and nothing else. A comment line of Copilot's file is
    read."""
    home = world.tmp_path / "app copilot home"
    home.mkdir()
    (home / "config.json").write_text(
        '// a comment of Copilot\n{"loggedInUsers": [{"login": "ana"}], "lastLoggedInUser": {"login": "ana"},'
        ' "trustedFolders": ["D:\\\\x"], "token": "not here"}\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("COPILOT_HOME", str(home))
    await run(world, monkeypatch, [])
    assert sandbox_record(world)["config"] == {
        "loggedInUsers": [{"login": "ana"}], "lastLoggedInUser": {"login": "ana"},
    }


async def test_a_later_attempt_reads_the_records_of_the_older_ones(world, monkeypatch):
    """The prompt, the session and the report of attempt 1 are read-only in
    attempt 2; the run folder stays read-write, so an output can be written
    again."""
    await run(world, monkeypatch, [write("{prompt_dir}/report.md", "First try.")])
    await run(world, monkeypatch, [], attempt=2)
    readwrite, readonly = policy_lists(world)
    assert str(world.run_folder) in readwrite
    stage = world.run_folder / "10-x"
    assert readonly[-5:] == [
        str(stage / "prompt-2.md"), str(stage / "prompt.md"), str(stage / "copilot-session.md"), str(stage / "report.md"),
        str(stage / "sandbox-fake0001.json"),
    ]


async def test_a_finished_stage_folder_is_read_only(world, monkeypatch):
    (world.run_folder / "05-before").mkdir()
    (world.run_folder / "10-x").mkdir()
    await run(world, monkeypatch, [], finished=["05-before", "10-x"])
    _, readonly = policy_lists(world)
    assert str(world.run_folder / "05-before") in readonly
    assert str(world.run_folder / "10-x") not in readonly


@pytest.mark.parametrize("record", ["run.log", "run-report.md", "run.json"])
async def test_a_missing_run_record_stops_the_attempt_before_copilot(world, monkeypatch, record):
    """Stop 2 (SPEC §5): each path of the lists must exist. A missing
    read-only record could be made by Copilot in its read-write run folder."""
    (world.run_folder / record).unlink()
    outcome, events = await run(world, monkeypatch, [say("never")])
    assert outcome.status == "failed" and outcome.ended_by == "copilot_error"
    assert record in outcome.reason and "does not exist" in outcome.reason
    assert events == []
    assert not (world.run_folder / "10-x" / "argv.json").exists()
    assert attempt_folders(world.attempts) == []


async def test_an_input_through_a_junction_stops_the_attempt_before_copilot(world, monkeypatch):
    """Stop 2: a path of the lists goes through no link or junction."""
    from tests.junctions import make_junction

    outside = world.tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("no", encoding="utf-8")
    make_junction(world.root / "files" / "way", outside)
    outcome, _ = await run(world, monkeypatch, [say("never")], reach=("files/way/secret.md",))
    assert outcome.ended_by == "copilot_error"
    assert "files/way/secret.md" in outcome.reason
    assert not (world.run_folder / "10-x" / "argv.json").exists()


async def test_args_add_dirs_in_mode_off(world, monkeypatch):
    await run(world, monkeypatch, [], model="gpt-test", sandbox=False)
    scripts = world.root / "agents/x/workflow/10-x/scripts"
    assert flags(world, "--add-dir") == [
        str(world.workspace), str(world.run_folder), str(scripts), str(world.root / "files")
    ]
    assert flags(world, "--share") == [str(world.run_folder / "10-x/copilot-session.md")]
    assert flags(world, "--model") == ["gpt-test"]


def run_records(world: World) -> list[str]:
    """The deny rules of the run's own records (ruling R34, F5)."""
    return [f"write({world.run_folder / name})" for name in ("run-report.md", "run.json", "run.log")]


async def test_the_deny_rules_are_absolute_and_hold_the_attached_scripts(world, monkeypatch):
    await run(world, monkeypatch, [], sandbox=False)
    denied = flags(world, "--deny-tool")
    assert denied == [
        f"write({world.root / 'canvas.json'})",
        f"write({world.root / 'history'})",
        f"write({world.root / 'agents/x/agent.json'})",
        f"write({world.root / 'agents/x/workflow/10-x/scripts'})",
        *run_records(world),
        # The folder of the wired input: read-only to the stage (F6).
        f"write({world.root / 'files'})",
    ]
    assert all(Path(rule[len("write("):-1]).is_absolute() for rule in denied)


async def test_a_stage_with_no_scripts_folder_gets_no_scripts_dir_and_no_rule_for_it(world, monkeypatch):
    shutil.rmtree(world.root / "agents/x/workflow/10-x/scripts")
    await run(world, monkeypatch, [], sandbox=False)
    assert flags(world, "--add-dir") == [str(world.workspace), str(world.run_folder), str(world.root / "files")]
    assert flags(world, "--deny-tool") == [
        f"write({world.root / 'canvas.json'})",
        f"write({world.root / 'history'})",
        f"write({world.root / 'agents/x/agent.json'})",
        *run_records(world),
        f"write({world.root / 'files'})",
    ]


async def test_each_reach_folder_is_read_only_but_not_the_own_folders(world, monkeypatch):
    """An upstream run folder and the folder of an input get a deny rule; the
    workspace and the run folder never do, also when the reach names a file
    in them (ruling R34, F6)."""
    upstream = "agents/y/runs/r1/out.csv"
    (world.root / "agents/y/runs/r1").mkdir(parents=True)
    (world.root / upstream).write_text("a\n", encoding="utf-8")
    await run(
        world, monkeypatch, [], sandbox=False,
        reach=[INPUT, upstream, f"{RUN_REL}/10-x/prompt.md", "agents/x/workspace/notes.md"],
    )
    denied = flags(world, "--deny-tool")
    assert denied[-2:] == [f"write({world.root / 'files'})", f"write({world.root / 'agents/y/runs/r1'})"]
    assert f"write({world.workspace})" not in denied
    assert f"write({world.run_folder})" not in denied
    assert f"write({world.run_folder / '10-x'})" not in denied
    assert flags(world, "--add-dir")[-2:] == [str(world.root / "files"), str(world.root / "agents/y/runs/r1")]


async def test_a_missing_workspace_is_named_before_copilot_starts(world, monkeypatch):
    """Not "[WinError 267]": the stage fails and names the folder to make
    again (ruling R34, F15)."""
    shutil.rmtree(world.workspace)
    outcome, events = await run(world, monkeypatch, [say("never")])
    assert outcome.status == "failed" and outcome.ended_by == "copilot_error"
    assert str(world.workspace) in outcome.reason
    assert "Make the folder again" in outcome.reason
    assert events == []
    assert not (world.run_folder / "10-x" / "argv.json").exists()


async def test_one_spelling_of_the_root_through_a_junction(tmp_path, monkeypatch):
    """The projects root is a junction (ruling R34, F3): the settings resolve
    it one time, so the cwd of Copilot, the paths of the prompt and the deny
    rules have the same prefix."""
    from tests.junctions import make_junction
    from wocai.settings import load_settings

    target = tmp_path / "real root"
    target.mkdir()
    make_junction(tmp_path / "link root", target)
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "link root"))
    store = ProjectStore(projects_root=load_settings().projects_root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="x", name="x"), USER)
    await store.apply(
        CreateRunFolder(project="demo", agent="x", run_id=RUN_ID), Author(kind="agent_run", id=RUN_ID)
    )
    world = World(tmp_path, store)
    make_run_records(world.run_folder)
    _, events = await run(world, monkeypatch, [shell("python", "-c", "import os; print(os.getcwd())")], reach=())
    prefix = str(target.resolve() / "demo")
    cwd = next(event for event in events if event.kind == "output").text.strip()
    argv = json.loads((world.run_folder / "10-x" / "argv.json").read_text(encoding="utf-8"))
    pointer = argv[argv.index("-p") + 1]
    assert cwd == str(target.resolve() / "demo" / "agents" / "x" / "workspace")
    assert f"Read the file {prefix}\\" in pointer
    readwrite, readonly = policy_lists(world)
    in_project = [*readwrite[:2], *readonly[len(FIXED):]]
    assert len(in_project) == 7  # workspace, run folder, scripts, three records, the prompt
    assert all(path.startswith(f"{prefix}\\") for path in in_project)


async def test_the_events_reach_the_caller(world, monkeypatch):
    _, events = await run(world, monkeypatch, [say("Reading the input."), shell("python", "-c", "print('hi')")])
    # Sandbox mode: the shell gives a start and a complete (F20).
    assert [event.kind for event in events] == ["message", "tool", "output"]
    assert events[2].text.strip() == "hi"


# -- the toolset, called directly ------------------------------------------


def toolset(world: World) -> StageToolset:
    return StageToolset(store=world.store, project="demo", agent="x", run_id=RUN_ID)


async def call(tools: StageToolset, name: str, **arguments):
    return await tools.dispatch(ToolCall(name=name, arguments=arguments))


async def test_a_stage_attempt_cannot_delete_a_stage(world, monkeypatch):
    """SPEC §6a: delete-stage is a tool of a turn. The command does not know
    it in a stage attempt, a request written straight into the calls folder
    is refused, and the stage folder stays."""
    direct = (
        "import json, os, secrets, time; "
        "calls = os.environ['WOCAI_CALLS']; name = secrets.token_hex(16); "
        "temporary = os.path.join(calls, name + '.request.tmp'); "
        "json.dump({'name': 'delete_stage', 'arguments': {'agent': 'x', 'folder': '10-x'}}, open(temporary, 'w')); "
        "os.rename(temporary, os.path.join(calls, name + '.request.json')); "
        "answer = os.path.join(calls, name + '.response.json'); "
        "[time.sleep(0.05) for _ in range(600) if not os.path.exists(answer)]; "
        "print(open(answer, encoding='utf-8').read())"
    )
    outcome, events = await run(
        world, monkeypatch,
        [
            shell("wocai", "delete-stage", "--agent", "x", "--folder", "10-x"),
            shell("python", "-c", direct),
            *finish_stage(report="Tried."),
        ],
    )
    assert outcome.status == "finished", outcome.reason
    text = outputs_text(events)
    assert "There is no command named delete-stage" in text
    assert "There is no tool called 'delete_stage'" in text
    assert (world.root / "agents/x/workflow/10-x/rules.md").is_file()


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


@pytest.mark.parametrize(
    "text",
    [
        r"\\host.example\share\out.md",
        "//host.example/share/out.md",
        r"\\?\C:\out.md",
        r"\\.\pipe\some-pipe",
        r"\\?\UNC\host.example\share\out.md",
        r"Z:\elsewhere\out.md",
    ],
)
async def test_an_output_off_this_computer_is_refused_with_no_disk_call(world, monkeypatch, text):
    """BUG-055: the text comes from the agent. A UNC or device path must not
    reach `Path.resolve`, which opens it: the app is not sandboxed, so that
    would be a DNS lookup and an SMB attempt, or a pipe opened."""
    touched: list[str] = []
    real_resolve = Path.resolve

    def resolve(self, strict=False):
        spelled = str(self)
        if spelled.startswith(("\\\\", "//")) or spelled.upper().startswith("Z:"):
            touched.append(spelled)
        return real_resolve(self, strict)

    monkeypatch.setattr(Path, "resolve", resolve)
    result = await call(toolset(world), "finish_stage", outputs=[text], report="Done.")
    assert result.is_error
    assert "is not in this run's folder" in result.content
    assert touched == []


async def test_an_absolute_output_through_the_spelling_of_the_root_is_kept(world):
    """The project root as the app spells it, before it resolves, is in the
    project too."""
    (world.run_folder / "out.md").write_text("x", encoding="utf-8")
    root = world.store.project_root("demo")
    spelled = str(root) + "\\" + RUN_REL.replace("/", "\\") + "\\out.md"
    result = await call(toolset(world), "finish_stage", outputs=[spelled], report="Done.")
    assert not result.is_error, result.content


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
        attempt=1,
        sandbox=True,
    )
    assert "stage 2 of 3" in prompt
    assert "D:\\Ana Maria\\files\\raport ştiinţific.pdf" in prompt
    assert "D:\\Ana Maria\\run\\10-items.csv" in prompt
    assert "D:\\Ana Maria\\run\\report.md — The report." in prompt
    assert "wocai finish-stage --outputs" in prompt
    assert "wocai fail-stage --tried" in prompt
    assert "Do not stop before one of the two commands succeeded." in prompt
    assert "UTF-16" in prompt
    assert "Do not run pip" in prompt
    assert '--report "@D:\\Ana Maria\\run\\20-report\\report.md"' in prompt
    assert "This is attempt" not in prompt


def test_each_attempt_has_its_own_report_draft():
    """Attempt 2 does not write over the report draft of attempt 1: the
    draft has the suffix of the attempt, as the prompt has (ruling R34, F7)."""

    def report_line(attempt: int) -> str:
        prompt = stage_prompt(
            soul="", rules="", agent="x", stage_folder="10-x", position=(1, 1), run_folder="R",
            manifest=Manifest(), previous=None, attempt=attempt,
            sandbox=True,
        )
        return next(line for line in prompt.splitlines() if "wocai finish-stage --outputs" in line)

    assert '--report "@R\\10-x\\report.md"' in report_line(1)
    assert '--report "@R\\10-x\\report-2.md"' in report_line(2)
    assert '--report "@R\\10-x\\report-3.md"' in report_line(3)


def test_a_resumed_stage_is_told_how_the_last_attempt_ended():
    prompt = stage_prompt(
        soul="", rules="", agent="x", stage_folder="10-x", position=(1, 1), run_folder="R",
        manifest=Manifest(),
        previous=PreviousAttempt(attempt=1, ended_by="no_result", reason="It stopped early."),
        attempt=2,
        sandbox=True,
    )
    assert "This is attempt 2 at this stage." in prompt
    assert "It stopped early." in prompt
    assert "without wocai finish-stage" in prompt


def test_a_stage_run_says_so_and_names_the_source():
    prompt = stage_prompt(
        soul="", rules="", agent="x", stage_folder="20-x", position=(2, 2), run_folder="R",
        manifest=Manifest(stage_run=True, prior_source="20261001-000000"),
        previous=None,
        attempt=1,
        sandbox=True,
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


def test_a_reach_folder_in_an_own_folder_is_checked_as_it_resolves(world):
    """A reach path that is spelled in the workspace but leaves the project
    fails closed; it is not skipped as one of the stage's own folders."""
    from wocai.copilot.open_mode import reach_folders
    from wocai.store.paths import PathError

    own = ["agents/x/workspace", RUN_REL]
    assert reach_folders(world.root, own, ["agents/x/workspace/sub/a.md", INPUT]) == ["files"]
    with pytest.raises(PathError):
        reach_folders(world.root, own, ["agents/x/workspace/../../../../outside/a.md"])


async def test_an_oplock_in_the_attempt_does_not_stop_its_time_limit(world, monkeypatch):
    """H1: code in the attempt holds a batch oplock on the answer name of
    its request. The answer waits in a worker thread; the event loop goes
    on, the time limit ends the attempt, kill_tree ends the holder and its
    oplock, and the attempt folder goes."""
    from tests.test_copilot_runner import alive

    holder = Path(__file__).with_name("oplock_holder.py")
    pid_file = world.tmp_path / "holder.pid"
    loop = asyncio.get_running_loop()
    gaps: list[float] = []
    done = asyncio.Event()

    async def tick() -> None:
        last = loop.time()
        while not done.is_set():
            await asyncio.sleep(0.01)
            now = loop.time()
            gaps.append(now - last)
            last = now

    ticker = asyncio.create_task(tick())
    started = loop.time()
    try:
        outcome, _ = await run(
            world, monkeypatch,
            [shell("python", str(holder), "--background", "-", "a" * 32, "120", str(pid_file)), {"sleep": 120}],
            time_limit_s=4,
        )
    finally:
        done.set()
        await ticker
    assert outcome.ended_by == "time_limit"
    assert loop.time() - started < 30
    assert max(gaps) < 0.5
    assert not alive(int(pid_file.read_text(encoding="utf-8")))
    assert attempt_folders(world.attempts) == []


async def test_a_tools_file_that_cannot_be_written_is_a_fault_of_wocai(world, monkeypatch):
    """W6: not a Copilot error: the OSError goes up (the run manager records
    internal_error), Copilot never starts, and the folder still goes."""

    def broken(folder, text):
        raise OSError(28, "There is not enough space on the disk")

    monkeypatch.setattr(world.attempts, "write_tools", broken)
    with pytest.raises(OSError, match="not enough space"):
        await run(world, monkeypatch, [say("never")])
    assert attempt_folders(world.attempts) == []
    assert not (world.run_folder / "10-x" / "argv.json").exists()


@pytest.mark.parametrize("sandbox", [True, False])
def test_the_working_agreement_has_the_lines_of_sandbox_mode_only_in_sandbox_mode(sandbox):
    """SPEC §5: in sandbox mode the agent is told about $env:TEMP, the
    missing network, git and node, and the PowerShell line to ignore."""
    prompt = stage_prompt(
        soul="s", rules="r", agent="x", stage_folder="10-x", position=(1, 1), run_folder="R",
        manifest=Manifest(), previous=None, attempt=1, sandbox=sandbox,
    )
    for line in ("$env:TEMP", "no internet, no local", "InitializeDefaultDrives"):
        assert (line in prompt) is sandbox, line


@pytest.mark.parametrize(
    "reach, words",
    [
        (("canvas.json",), "a file that Wocai owns"),
        (("CANVAS.JSON",), "a file that Wocai owns"),
        (("agents/x/agent.json",), "a file that Wocai owns"),
        (("history",), "a file that Wocai owns"),
        (("files",), "is not a file"),
    ],
)
async def test_an_input_that_is_not_a_plain_project_file_stops_the_attempt(world, monkeypatch, reach, words):
    """SPEC §5: inputs are files, never their folders, and the stage has no
    access to canvas.json, history or agent.json (security review M1)."""
    outcome, events = await run(world, monkeypatch, [say("never")], reach=reach)
    assert outcome.status == "failed" and outcome.ended_by == "copilot_error"
    assert outcome.reason.startswith("Sandbox stop (the lists): ")
    assert words in outcome.reason
    assert events == []
    assert not (world.run_folder / "10-x" / "argv.json").exists()


async def test_an_input_with_a_second_name_stops_the_attempt(world, monkeypatch):
    """A hard link could give the sandbox a file outside the project
    (security review L3)."""
    os.link(world.root / INPUT, world.tmp_path / "second name.pdf")
    outcome, _ = await run(world, monkeypatch, [say("never")])
    assert outcome.ended_by == "copilot_error"
    assert "more than one name" in outcome.reason


async def test_the_outputs_of_earlier_stages_are_read_only(world, monkeypatch):
    """SPEC §5 (the user's decision of 2026-11-10): an output of an earlier
    stage, also one outside its stage folder, and a copy of a stage run are
    read-only for a later stage."""
    (world.run_folder / "out.csv").write_text("a\n", encoding="utf-8")
    await run(world, monkeypatch, [], produced=(f"{RUN_REL}/out.csv",))
    readwrite, readonly = policy_lists(world)
    assert str(world.run_folder) in readwrite
    assert str(world.run_folder / "out.csv") in readonly


async def test_a_missing_output_of_an_earlier_stage_stops_the_attempt(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [say("never")], produced=(f"{RUN_REL}/gone.csv",))
    assert outcome.ended_by == "copilot_error"
    assert "gone.csv" in outcome.reason and "does not exist" in outcome.reason


@pytest.mark.parametrize(
    "place",
    [
        "agents/x/workspace/.github",
        "agents/x/workspace/.MCP.json",
        "agents/x/workspace/.git",
        "agents/x/AGENTS.md",
        "agents/.vscode",
        ".claude",
    ],
)
async def test_a_settings_file_of_copilot_in_the_working_folder_stops_the_attempt(world, monkeypatch, place):
    """Stop 2 (the user's decision of 2026-11-10): Copilot can read such a
    file in its working folder or above it as its own settings."""
    target = world.root / place
    if "." in target.name[1:]:
        target.write_text("{}", encoding="utf-8")
    else:
        target.mkdir()
    outcome, events = await run(world, monkeypatch, [say("never")])
    assert outcome.ended_by == "copilot_error"
    assert outcome.reason.startswith("Sandbox stop (the lists): ")
    assert target.name in outcome.reason and "its own settings" in outcome.reason
    assert events == []



# -- the sandbox stops after the lists (SPEC §5, stops 1 and 3 to 6) --------

UNSANDBOXED_SHELL = {
    "emit": {
        "type": "tool.execution_complete",
        "data": {"toolCallId": "call_x", "toolName": "powershell", "result": {"content": "ran"}},
    }
}


async def test_stop_1_a_version_whose_sandbox_was_not_checked(world, monkeypatch):
    from wocai.copilot import sandbox

    monkeypatch.setattr(sandbox, "TESTED_VERSIONS", frozenset({"9.9.9"}))
    outcome, events = await run(world, monkeypatch, [say("never")])
    assert outcome.ended_by == "copilot_error"
    assert outcome.reason.startswith("Sandbox stop (the version): Copilot CLI 1.2.3 ")
    assert "9.9.9" in outcome.reason
    assert events == []
    assert not (world.run_folder / "10-x" / "argv.json").exists()
    assert attempt_folders(world.attempts) == []


async def test_stop_3_a_line_of_standard_error_ends_copilot_at_once(world, monkeypatch):
    started = time.monotonic()
    outcome, _ = await run(
        world, monkeypatch, [{"stderr": "error: the sandbox is unavailable on this computer"}, {"sleep": 60}],
        time_limit_s=120,
    )
    assert time.monotonic() - started < 40
    assert outcome.ended_by == "copilot_error"
    assert outcome.reason.startswith("Sandbox stop (standard error): ")
    assert "unavailable" in outcome.reason


async def test_stop_4_a_policy_with_a_path_that_wocai_did_not_list(world, monkeypatch):
    started = time.monotonic()
    outcome, _ = await run(
        world, monkeypatch,
        [{"policy_extra": "C:\\Windows\\Temp"}, shell("python", "-c", "print(1)"), {"sleep": 60}],
        time_limit_s=120,
    )
    assert time.monotonic() - started < 40
    assert outcome.ended_by == "copilot_error"
    assert outcome.reason.startswith("Sandbox stop (the policy): ")
    assert "c:\\windows\\temp" in outcome.reason


async def test_stop_4_a_shell_command_with_no_policy_file(world, monkeypatch):
    outcome, _ = await run(
        world, monkeypatch, [{"policy_remove": True}, shell("python", "-c", "print(1)"), {"sleep": 60}],
        time_limit_s=120,
    )
    assert outcome.reason == "Sandbox stop (the policy): a shell command ran, and Copilot wrote no policy file."


async def test_stop_5_a_shell_command_with_no_sandbox(world, monkeypatch):
    started = time.monotonic()
    outcome, _ = await run(world, monkeypatch, [UNSANDBOXED_SHELL, {"sleep": 60}], time_limit_s=120)
    assert time.monotonic() - started < 40
    assert outcome.ended_by == "copilot_error"
    assert outcome.reason.startswith("Sandbox stop (the shell): ")


async def test_stop_5_a_shell_start_with_no_complete_counts_at_the_end_before_finish_stage(world, monkeypatch):
    """A sandbox stop comes first: a recorded finish-stage cannot hide it."""
    start = {"emit": {"type": "tool.execution_start", "data": {"toolCallId": "call_open", "toolName": "powershell"}}}
    outcome, _ = await run(world, monkeypatch, [*finish_stage(report="Done."), start])
    assert outcome.status == "failed" and outcome.ended_by == "copilot_error"
    assert outcome.reason == "Sandbox stop (the end): a shell command of Copilot started and did not complete."


async def test_stop_5_a_dropped_line_counts_at_the_end(world, monkeypatch):
    from wocai.copilot import runner as runner_module

    monkeypatch.setattr(runner_module, "_MAX_LINE_BYTES", 4096)
    outcome, events = await run(world, monkeypatch, [say("x" * 10_000)])
    assert any(event.kind == "raw" and "was dropped" in event.text for event in events)
    assert outcome.reason == "Sandbox stop (the end): a line of Copilot's output was too long and was not read."


async def test_stop_6_a_policy_that_changed_after_the_last_tool(world, monkeypatch):
    """Stop 6 compares all policy files again at the end, before the end of
    the attempt is decided; it comes before the recorded finish-stage."""
    outcome, _ = await run(
        world, monkeypatch, [*finish_stage(report="Done."), {"policy_extra": "D:\\elsewhere", "list": "readwritePaths"}]
    )
    assert outcome.status == "failed" and outcome.ended_by == "copilot_error"
    assert outcome.reason.startswith("Sandbox stop (the policy): ")
    assert "d:\\elsewhere" in outcome.reason


async def test_a_time_limit_with_a_shell_command_in_flight_is_a_time_limit(world, monkeypatch):
    start = {"emit": {"type": "tool.execution_start", "data": {"toolCallId": "call_long", "toolName": "powershell"}}}
    outcome, _ = await run(world, monkeypatch, [start, {"sleep": 60}], time_limit_s=3)
    assert outcome.ended_by == "time_limit"


async def test_mode_off_has_no_stops(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [UNSANDBOXED_SHELL, *finish_stage(report="Done.")], sandbox=False)
    assert outcome.status == "finished", outcome.reason



async def test_a_sandbox_stop_ends_every_process_of_copilot(world, monkeypatch):
    """The stop path ends the whole process tree at once: a child of
    Copilot is gone after the stop."""
    from tests.test_copilot_runner import alive

    outcome, _ = await run(
        world, monkeypatch, [{"child_sleep": 60}, UNSANDBOXED_SHELL, {"sleep": 60}], time_limit_s=120,
    )
    assert outcome.reason.startswith("Sandbox stop (the shell): ")
    pid = int((world.workspace / "child.pid").read_text(encoding="utf-8"))
    assert not alive(pid)


async def test_a_copilot_error_during_a_shell_command_keeps_its_own_reason(world, monkeypatch):
    """Code review of step 6, S5: the end check counts an open shell only
    after an exit with code 0, so Copilot's own error line stays."""
    start = {"emit": {"type": "tool.execution_start", "data": {"toolCallId": "call_open", "toolName": "powershell"}}}
    outcome, _ = await run(world, monkeypatch, [start, {"stderr": "fatal: the model went away"}, {"exit": 4}])
    assert outcome.ended_by == "copilot_error"
    assert outcome.reason == "fatal: the model went away"



async def test_the_records_of_a_sandboxed_attempt_are_copied_into_the_stage_folder(world, monkeypatch):
    """SPEC §5, "The trail": the session file and the policy files go from
    the attempt folder into the stage folder, with the attempt's suffix,
    and the outcome says what the attempt observed of the sandbox."""
    first, _ = await run(world, monkeypatch, [*finish_stage(report="One.")])
    second, _ = await run(world, monkeypatch, [*finish_stage(report="Two.")], attempt=2)
    stage = world.run_folder / "10-x"
    assert (stage / "copilot-session.md").read_text(encoding="utf-8").startswith("# Fake Copilot session")
    assert (stage / "copilot-session-2.md").is_file()
    assert json.loads((stage / "sandbox-fake0001.json").read_text(encoding="utf-8"))["filesystem"]["deniedPaths"] == []
    assert (stage / "sandbox-fake0001-2.json").is_file()
    assert first.session_file == "10-x/copilot-session.md" and second.session_file == "10-x/copilot-session-2.md"
    assert (first.sandbox, first.copilot_version) == ("on", "1.2.3")
    assert attempt_folders(world.attempts) == []


async def test_the_end_check_alone_shows_the_sandbox_on(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [say("nothing to do")])
    assert outcome.sandbox == "on"  # the end check read the policy file of the session


async def test_mode_off_says_off_and_copies_nothing(world, monkeypatch):
    outcome, _ = await run(world, monkeypatch, [*finish_stage(report="Done.")], sandbox=False)
    assert (outcome.sandbox, outcome.copilot_version) == ("off", None)
    assert not any(path.name.startswith("sandbox-") for path in (world.run_folder / "10-x").iterdir())
