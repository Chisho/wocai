"""Script runs (copilot-local design §8.2): one script of an agent, as a
run of its own, as a local subprocess of the venv's Python. The executor,
the store and the run manager are the real ones; an agent run beside one is
the fake Copilot."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from tests.copilot_helpers import call_server, finish_stage, write_script
from tests.copilot_helpers import write as write_action
from tests.local_runs import run_manager
from wocai.copilot.tokens import TokenRegistry
from wocai.runtime.runs import RunManager
from wocai.runtime.scripts import LocalScriptExecutor
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    CreateStage,
    UpdateAgentSettings,
    WriteFile,
)
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
PROJECT = "p"
KEY = "sk-script-run-leak-0123456789"


class Gate:
    """Each agent stage of this file is the fake Copilot that waits for the
    file `release` in the workspace (its working folder), then finishes.
    `set` writes that file."""

    def __init__(self, store: ProjectStore) -> None:
        self._store = store

    def set(self) -> None:
        (self._store.project_root(PROJECT) / "agents/a/workspace/release").write_text("go")


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY))
    await store.apply(CreateProject(name=PROJECT), USER)
    await store.apply(CreateAgent(project=PROJECT, name="a", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project=PROJECT, agent="a", name="work"), USER)
    stage = [{"wait_for": "release"}, write_action("{run_dir}/out.md", "x"), *finish_stage("{run_dir}/out.md")]
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(write_script(tmp_path, stage)))
    tokens = TokenRegistry()
    gate = Gate(store)
    with call_server(tokens) as url:
        runs = run_manager(store=store, config=config, tokens=tokens, base_url=url)
        yield store, config, runs, gate
        gate.set()
        await settle(runs)


def spelled(key: str) -> str:
    """A Python expression that makes `key` at run time, so the script's
    own text does not hold it."""
    half = len(key) // 2
    return f"{key[:half]!r} + {key[half:]!r}"


async def settle(runs: RunManager) -> None:
    await asyncio.gather(*list(runs._tasks.values()), return_exceptions=True)


async def write(store: ProjectStore, relpath: str, text: str) -> None:
    await store.apply(WriteFile(project=PROJECT, path=relpath, text=text), USER)


async def run_script(runs: RunManager, path: str, args: list[str] | None = None):
    state = await runs.start_script(PROJECT, "a", path, args or [], USER)
    return await runs.wait(PROJECT, "a", state.run_id, timeout_s=60)


HELLO = "agents/a/workspace/hello.py"


async def test_a_script_run_makes_a_complete_run_folder(world):
    store, _, runs, _ = world
    await write(
        store, HELLO,
        "import pathlib, sys\nprint('hi', *sys.argv[1:])\npathlib.Path('made.txt').write_text('x')\n",
    )
    started = await runs.start_script(PROJECT, "a", HELLO, ["x y"], USER)
    assert started.kind == "script" and started.status == "running"
    state = await runs.wait(PROJECT, "a", started.run_id, timeout_s=60)
    assert state.kind == "script" and state.status == "finished"
    assert state.script.path == HELLO and state.script.args == ["x y"]
    assert state.script.exit_code == 0 and state.script.ended == "exit"
    assert state.script.made == ["made.txt"]
    assert state.script.duration_s is not None
    assert state.script_limits is not None and state.stages == [] and state.model is None
    folder = f"agents/a/runs/{state.run_id}"
    # The streams are kept as the script wrote them: print() writes CRLF on Windows.
    assert store.read_file(PROJECT, f"{folder}/stdout.txt").text == "hi x y\r\n"
    assert store.read_file(PROJECT, f"{folder}/stderr.txt").text == ""
    report = store.read_file(PROJECT, f"{folder}/run-report.md").text
    assert report.startswith(f"# Script run {state.run_id} — a\n")
    assert f"- Script: {HELLO}" in report
    assert "## Script — " in report and "exit code 0" in report
    assert f"python {HELLO} 'x y'" in report
    assert "- Made: made.txt" in report
    log = store.read_file(PROJECT, f"{folder}/run.log").text
    assert "[script]" in log and "[end]" in log


async def test_a_crashing_script_is_a_failed_but_complete_record(world):
    store, _, runs, _ = world
    await write(store, "agents/a/workspace/crash.py", "raise SystemExit('boom')\n")
    state = await run_script(runs, "agents/a/workspace/crash.py")
    assert state.status == "failed" and state.script.exit_code == 1
    assert state.script.ended == "exit" and state.reason == "exit code 1"
    folder = f"agents/a/runs/{state.run_id}"
    assert "boom" in store.read_file(PROJECT, f"{folder}/stderr.txt").text
    assert "exit code 1" in store.read_file(PROJECT, f"{folder}/run-report.md").text


async def test_a_script_runs_streams_are_in_its_run_log_once_under_the_script_line(world):
    """R4: the executor does not stream. So a script run's run.log gets the
    end of each stream one time, when the script ends: after its [script]
    line, before its [end] line, redacted."""
    store, _, runs, _ = world
    path = "agents/a/workspace/crash.py"
    await write(store, path, f"print('token:', {spelled(KEY)})\nraise ValueError('deliberate crash')\n")
    state = await run_script(runs, path)
    assert state.status == "failed"
    log = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/run.log").text
    assert KEY not in log
    lines = log.splitlines()
    start = next(index for index, line in enumerate(lines) if " [script] " in line)
    end = next(index for index, line in enumerate(lines) if " [end] " in line)
    between = lines[start + 1 : end]
    assert between[0] == "    stdout | token: [redacted]"
    assert between[-1] == "    stderr | ValueError: deliberate crash"
    assert all(line.startswith(("    stdout | ", "    stderr | ")) for line in between)
    assert lines.count("    stdout | token: [redacted]") == 1


async def test_a_script_with_no_output_adds_no_stream_line(world):
    store, _, runs, _ = world
    path = "agents/a/workspace/quiet.py"
    await write(store, path, "pass\n")
    state = await run_script(runs, path)
    assert state.status == "finished"
    lines = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/run.log").text.splitlines()
    start = next(index for index, line in enumerate(lines) if " [script] " in line)
    assert " [end] " in lines[start + 1]


async def test_a_script_that_runs_too_long_is_a_timeout(world):
    store, config, runs, _ = world
    settings = config.app_settings()
    config.save_app_settings(
        settings.model_copy(update={"defaults": settings.defaults.model_copy(update={"script_timeout_s": 1})})
    )
    await write(store, "agents/a/workspace/slow.py", "import time\ntime.sleep(30)\n")
    state = await run_script(runs, "agents/a/workspace/slow.py")
    assert state.status == "failed" and state.script.ended == "timeout"
    assert state.script.exit_code is None and "timed out" in state.reason


async def test_the_script_runs_with_the_venvs_python(world):
    store, _, runs, _ = world
    await write(store, HELLO, "import sys\nprint(sys.prefix)\n")
    state = await run_script(runs, HELLO)
    out = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/stdout.txt").text
    assert Path(out.strip()) == runs._executor.venv_scripts.parent


async def test_a_key_the_script_prints_is_redacted_in_its_streams(world):
    store, _, runs, _ = world
    await write(
        store, HELLO, f"import sys\nkey = {spelled(KEY)}\nprint(key)\nprint(key, file=sys.stderr)\n"
    )
    state = await run_script(runs, HELLO)
    folder = f"agents/a/runs/{state.run_id}"
    for name in ("stdout.txt", "stderr.txt"):
        assert KEY not in store.read_file(PROJECT, f"{folder}/{name}").text


async def test_a_key_cut_by_the_output_cap_is_redacted_and_the_note_kept(world):
    store, config, runs, _ = world
    settings = config.app_settings()
    config.save_app_settings(
        settings.model_copy(update={"defaults": settings.defaults.model_copy(update={"script_output_cap_bytes": 1024})})
    )
    # The cap cuts inside the key: the redactor must see the stream's own
    # end, not the executor's note after it.
    await write(store, HELLO, f"import sys\nsys.stdout.write('x' * 1010 + {spelled(KEY)})\n")
    state = await run_script(runs, HELLO)
    out = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/stdout.txt").text
    assert KEY[:12] not in out
    assert "[wocai: output truncated" in out


async def test_a_helper_left_running_is_killed_and_the_record_says_so(world):
    """The script ends at once and leaves a helper that would sleep 60 s.
    The run ends when the script ends, the helper is dead, and run.json and
    the report say what occurred."""
    import subprocess
    import time

    store, _, runs, _ = world
    helper = (
        "import os, pathlib, time; "
        "pathlib.Path('helper.pid').write_text(str(os.getpid())); time.sleep(60)"
    )
    await write(
        store, HELLO,
        "import pathlib, subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-c', {helper!r}])\n"
        "while not pathlib.Path('helper.pid').exists():\n"
        "    time.sleep(0.05)\n",
    )
    started = time.monotonic()
    state = await run_script(runs, HELLO)
    assert time.monotonic() - started < 15
    assert state.status == "failed" and state.script.ended == "killed"
    assert state.script.exit_code == 0
    assert state.reason == (
        "exit code 0, but a process the script started was still running after the script "
        "ended and was killed"
    )
    folder = f"agents/a/runs/{state.run_id}"
    report = store.read_file(PROJECT, f"{folder}/run-report.md").text
    assert "- Ended: the script exited, and Wocai killed a process it started that was still running" in report
    pid = store.read_file(PROJECT, f"{folder}/helper.pid").text
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        listing = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True
        ).stdout
        if f'"{pid}"' not in listing:
            break
        time.sleep(0.1)
    assert f'"{pid}"' not in listing, f"the helper {pid} is still running"


async def test_a_script_run_and_an_agent_run_of_one_agent_run_together(world):
    store, _, runs, gate = world
    await write(store, HELLO, "print('hi')\n")
    agent_run = await runs.start(PROJECT, "a", USER)
    script_run = await runs.start_script(PROJECT, "a", HELLO, [], USER)
    assert script_run.run_id != agent_run.run_id
    assert runs.active_run_for(PROJECT, "a") == agent_run.run_id
    assert runs.live_script_run_for(PROJECT, "a") in (script_run.run_id, None)
    done = await runs.wait(PROJECT, "a", script_run.run_id, timeout_s=60)
    assert done.status == "finished"
    # The agent run is still live, and it still holds the agent.
    assert runs.active_run_for(PROJECT, "a") == agent_run.run_id
    gate.set()
    final = await runs.wait(PROJECT, "a", agent_run.run_id, timeout_s=60)
    assert final.status == "finished" and final.kind == "agent"


async def test_a_live_script_run_makes_the_project_busy_and_holds_its_agent(world, tmp_path):
    store, _, runs, _ = world
    await write(
        store, HELLO,
        "import pathlib, time\n"
        "for _ in range(600):\n"
        "    if pathlib.Path('go').exists():\n"
        "        break\n"
        "    time.sleep(0.05)\n",
    )
    state = await runs.start_script(PROJECT, "a", HELLO, [], USER)
    assert runs.live_script_run_for(PROJECT, "a") == state.run_id
    assert runs.active_run_for(PROJECT, "a") is None
    assert runs.busy(PROJECT) == f"a/{state.run_id}"
    assert f"a/{state.run_id}" in runs.live_run_ids(PROJECT)
    with pytest.raises(PathError) as held:
        runs.assert_no_live_run(PROJECT, "a")
    assert held.value.code == "run_in_progress"
    (store.project_root(PROJECT) / f"agents/a/runs/{state.run_id}/go").write_text("")
    done = await runs.wait(PROJECT, "a", state.run_id, timeout_s=60)
    assert done.status == "finished" and runs.busy(PROJECT) is None


async def test_a_starting_script_run_makes_the_project_busy_before_its_first_write(world, monkeypatch):
    """The claim comes before the first write, with no await between: an
    export pressed while the run folder is made must be refused."""
    store, _, runs, _ = world
    await write(store, HELLO, "print('hi')\n")
    seen: list[str | None] = []
    original = store.apply

    async def spy(cmd, author):
        if isinstance(cmd, CreateRunFolder):
            seen.append(runs.busy(PROJECT))
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    state = await runs.start_script(PROJECT, "a", HELLO, [], USER)
    assert seen == [f"a/{state.run_id} (starting)"]


async def test_a_starting_agent_run_makes_the_project_busy_before_its_first_write(world, monkeypatch):
    store, _, runs, _ = world
    seen: list[str | None] = []
    original = store.apply

    async def spy(cmd, author):
        if isinstance(cmd, CreateRunFolder):
            seen.append(runs.busy(PROJECT))
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    state = await runs.start(PROJECT, "a", USER)
    assert seen == [f"a/{state.run_id} (starting)"]


async def test_a_run_that_is_refused_after_its_claim_releases_it(world):
    store, _, runs, _ = world
    await store.apply(CreateAgent(project=PROJECT, name="empty", position=Position(x=0, y=0)), USER)
    await store.apply(UpdateAgentSettings(project=PROJECT, agent="empty", model="fake"), USER)
    with pytest.raises(PathError) as refused:
        await runs.start(PROJECT, "empty", USER)
    assert refused.value.code == "upstream_not_produced"
    assert runs.busy(PROJECT) is None
    runs.assert_no_live_run(PROJECT, "empty")


async def test_resume_refuses_a_script_run(world):
    store, _, runs, _ = world
    await write(store, "agents/a/workspace/crash.py", "raise SystemExit(3)\n")
    state = await run_script(runs, "agents/a/workspace/crash.py")
    assert state.status == "failed"
    with pytest.raises(PathError, match="script run"):
        await runs.resume(PROJECT, "a", state.run_id, USER)
    assert runs.busy(PROJECT) is None


async def test_a_script_run_can_be_cancelled(world):
    store, _, runs, _ = world
    await write(store, HELLO, "import time\ntime.sleep(30)\n")
    state = await runs.start_script(PROJECT, "a", HELLO, [], USER)
    await asyncio.sleep(0.5)
    final = await runs.cancel(PROJECT, "a", state.run_id)
    assert final.status == "cancelled" and final.script.ended == "cancelled"
    report = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/run-report.md").text
    assert "## Script — " in report and "cancelled" in report
    assert runs.live_script_run_for(PROJECT, "a") is None


@pytest.mark.parametrize(
    "path,code",
    [
        ("files/x.py", "invalid_name"),
        ("agents/b/workspace/x.py", "invalid_name"),
        ("agents/a/workspace/notes.md", "invalid_name"),
        ("agents/a/workspace/../../b/x.py", "invalid_name"),
        ("agents/a/workspace/absent.py", "not_found"),
    ],
)
async def test_a_script_outside_the_agent_folder_is_refused(world, path, code):
    store, _, runs, _ = world
    await store.apply(CreateAgent(project=PROJECT, name="b", position=Position(x=0, y=0)), USER)
    await store.apply(WriteFile(project=PROJECT, path="agents/b/workspace/x.py", text="print(1)\n"), USER)
    with pytest.raises(PathError) as refused:
        await runs.start_script(PROJECT, "a", path, [], USER)
    assert refused.value.code == code, refused.value.message
    assert store.list_runs(PROJECT, "a") == []
    assert runs.busy(PROJECT) is None


async def test_a_script_run_whose_python_does_not_start_fails_as_infrastructure(world, tmp_path):
    store, config, _, _ = world
    await write(store, HELLO, "print('hi')\n")
    runs = run_manager(
        store=store, config=config,
        executor=LocalScriptExecutor(venv_scripts=tmp_path / "no-venv" / "Scripts"),
    )
    state = await run_script(runs, HELLO)
    assert state.status == "failed" and state.script.ended == "infrastructure"
    assert state.script.exit_code is None
    assert "did not start" in state.reason and "no-venv" in state.reason
    report = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/run-report.md").text
    assert "## Script — " in report and "did not start" in report


# -- fix round 1 ------------------------------------------------------------


@pytest.mark.parametrize(
    "path,args",
    [(HELLO, ["--token", KEY]), (HELLO, [f"x{KEY}y"]), (f"agents/a/workspace/{KEY}.py", [])],
)
async def test_a_key_in_the_command_line_refuses_the_script_run(world, path, args):
    """Refused, not redacted: the command line reaches run.json, the run
    views, the report and the script's argv."""
    store, _, runs, _ = world
    await write(store, HELLO, "print('hi')\n")
    with pytest.raises(PathError, match="may not hold an API key") as refused:
        await runs.start_script(PROJECT, "a", path, args, USER)
    assert refused.value.code == "invalid_name"
    assert KEY not in refused.value.message
    assert store.list_runs(PROJECT, "a") == []
    assert store.list_dir(PROJECT, "agents/a/runs").paths == []


async def test_the_files_a_script_made_are_capped_and_say_there_are_more(world):
    store, _, runs, _ = world
    await write(
        store, HELLO,
        "import pathlib\nfor n in range(250):\n    pathlib.Path(f'f{n:03d}.txt').write_text('x')\n",
    )
    state = await run_script(runs, HELLO)
    assert state.status == "finished"
    assert len(state.script.made) == 200 and state.script.made_truncated is True
    assert state.script.made == sorted(state.script.made)
    assert "stdout.txt" not in state.script.made and "run.json" not in state.script.made
    report = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/run-report.md").text
    assert " and more\n" in report


async def test_a_few_files_made_are_not_marked_as_more(world):
    store, _, runs, _ = world
    await write(store, HELLO, "open('one.txt', 'w').write('x')\n")
    state = await run_script(runs, HELLO)
    assert state.script.made == ["one.txt"] and state.script.made_truncated is False


@pytest.mark.parametrize("agent", ["A", "nobody"])
async def test_an_agent_name_that_is_not_exactly_an_agent_folder_is_refused(world, agent):
    store, _, runs, _ = world
    await write(store, HELLO, "print('hi')\n")
    with pytest.raises(PathError) as refused:
        await runs.start_script(PROJECT, agent, f"agents/{agent}/workspace/hello.py", [], USER)
    assert refused.value.code == "not_found"
    with pytest.raises(PathError) as refused:
        await runs.start(PROJECT, agent, USER)
    assert refused.value.code == "not_found"
    assert runs.busy(PROJECT) is None


async def test_an_error_the_script_run_does_not_catch_still_writes_its_section(world):
    """The script makes a folder named stdout.txt: writing the stream fails.
    The run ends failed, as infrastructure, with its one section."""
    store, _, runs, _ = world
    await write(store, HELLO, "import os\nos.mkdir('stdout.txt')\n")
    state = await run_script(runs, HELLO)
    assert state.status == "failed" and state.script.ended == "infrastructure"
    report = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/run-report.md").text
    assert report.count("## Script — ") == 1


async def test_a_cancel_after_the_section_keeps_the_end_and_writes_no_second_section(
    world, monkeypatch
):
    store, _, runs, _ = world
    await write(store, HELLO, "print('hi')\n")
    original = store.apply
    key: list[str] = []

    async def spy(cmd, author):
        result = await original(cmd, author)
        if getattr(cmd, "path", "").endswith("run-report.md") and "## Script" in getattr(cmd, "text", ""):
            # The cancel lands right after the section, before the run ends.
            runs._inner[key[0]].cancel()
            await asyncio.sleep(0)
        return result

    monkeypatch.setattr(store, "apply", spy)
    started = await runs.start_script(PROJECT, "a", HELLO, [], USER)
    key.append(f"{PROJECT}/a/{started.run_id}")
    state = await runs.wait(PROJECT, "a", started.run_id, timeout_s=60)
    assert state.status == "cancelled"
    assert state.script.ended == "exit" and state.script.exit_code == 0
    report = store.read_file(PROJECT, f"agents/a/runs/{started.run_id}/run-report.md").text
    assert report.count("## Script — ") == 1


# -- final review ------------------------------------------------------------


@pytest.mark.parametrize("args", [["a"] * 257, ["a" * 4097], ["a" * 4096] * 17])
async def test_arguments_over_the_caps_refuse_the_script_run(world, args):
    """The run manager's own check, for every caller (the Assistant's
    run_script too): no run folder."""
    store, _, runs, _ = world
    await write(store, HELLO, "print('hi')\n")
    with pytest.raises(PathError, match="at most 256 arguments") as refused:
        await runs.start_script(PROJECT, "a", HELLO, args, USER)
    assert refused.value.code == "arguments_too_large"
    assert store.list_runs(PROJECT, "a") == []


async def test_a_nul_character_in_an_argument_refuses_the_script_run(world):
    store, _, runs, _ = world
    await write(store, HELLO, "print('hi')\n")
    with pytest.raises(PathError, match="NUL character") as refused:
        await runs.start_script(PROJECT, "a", HELLO, ["a\x00b"], USER)
    assert refused.value.code == "invalid_name"
    assert store.list_runs(PROJECT, "a") == []
    assert runs.busy(PROJECT) is None


def test_the_report_line_for_made_files_says_how_many_names_are_hidden():
    from wocai.runtime.report import script_section

    def made_line(hidden: int) -> str:
        section = script_section(
            when="2026-10-17", command="python x.py", exit_code=0, ended="exit",
            duration_s=1.0, made=["a.csv"], made_truncated=False, made_hidden=hidden,
        )
        return next(line for line in section.splitlines() if line.startswith("- Made:"))

    assert made_line(0) == "- Made: a.csv"
    assert made_line(2) == "- Made: a.csv (2 names hidden: the app cannot use them; rename them in VS Code)"


async def test_a_script_run_counts_the_names_it_made_that_the_app_cannot_use(world):
    """90 characters that are 3 bytes each in UTF-8: Windows holds the name,
    and it is over the app's limit of 255 bytes."""
    store, _, runs, _ = world
    await write(store, HELLO, "open('ok.txt', 'w').write('x')\nopen('\u65e5' * 90, 'w').write('x')\n")
    state = await run_script(runs, HELLO)
    assert state.script.made == ["ok.txt"]
    assert state.script.made_hidden == 1
    report = store.read_file(PROJECT, f"agents/a/runs/{state.run_id}/run-report.md").text
    assert "- Made: ok.txt (1 name hidden: the app cannot use it; rename it in VS Code)" in report
