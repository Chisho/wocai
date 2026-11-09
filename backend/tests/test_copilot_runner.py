"""The Copilot runner (copilot-local design §8.1), run against the fake
Copilot. The project root has a space and a non-ASCII letter in its name
(Review Focus 3). No test calls the real Copilot."""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from pathlib import Path

import pytest

from tests.copilot_helpers import REPO, VENV_SCRIPTS, fake_command, write_script
from wocai.copilot.events import CopilotEvent
from wocai.copilot.open_mode import Open, open_env
from wocai.copilot.runner import (
    PROMPT_POINTER,
    SANDBOX_FLAGS,
    CopilotMissing,
    CopilotRunner,
    CopilotUnavailable,
    copilot_args,
    resolve_command,
)
from wocai.copilot.sandbox import Sandboxed


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "Ana Maria" / "proiect ş"
    root.mkdir(parents=True)
    (root / "prompt.md").write_text("Do the job.\n", encoding="utf-8")
    return root


def message(text: str) -> dict:
    return {"emit": {"type": "assistant.message", "data": {"content": text}}}


class Collector:
    def __init__(self) -> None:
        self.events: list[CopilotEvent] = []

    async def __call__(self, event: CopilotEvent) -> None:
        self.events.append(event)


def runner() -> CopilotRunner:
    return CopilotRunner(command=fake_command(), venv_scripts=VENV_SCRIPTS)


def args_for(project: Path, *, prompt: str = "prompt.md") -> list[str]:
    return copilot_args(
        prompt_file=project / prompt, model=None, mode=Open(), share_file=project / "session.md"
    )


def fake_env(script: Path) -> dict[str, str]:
    """The environment of mode off, with the script of the fake."""
    return open_env({"FAKE_COPILOT_SCRIPT": str(script)}, VENV_SCRIPTS)


async def run_fake(project, tmp_path, actions, *, time_limit_s=60.0, on_event=None, args=None):
    script = write_script(tmp_path, actions)
    return await runner().run(
        cwd=project,
        args=args or args_for(project),
        env=fake_env(script),
        time_limit_s=time_limit_s,
        on_event=on_event or Collector(),
    )


def alive(pid: int) -> bool:
    listing = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True, check=True
    ).stdout
    return f'"{pid}"' in listing


def test_args_in_sandbox_mode():
    """Sandbox mode: the flags of the sandbox, and no --add-dir and no deny
    rule (the policy file holds the lists)."""
    args = copilot_args(
        prompt_file=Path("D:/Ana Maria/proiect ş/prompt.md"),
        model=None,
        mode=Sandboxed(project=Path("D:/p"), readwrite=("files",), readonly=("canvas.json",)),
        share_file=Path("D:/x/session.md"),
    )
    assert args == [
        "-p", PROMPT_POINTER.format(path=Path("D:/Ana Maria/proiect ş/prompt.md")),
        "--output-format", "json", "--no-ask-user", "--no-color", "--allow-all-tools",
        "--sandbox", "--no-auto-update", "--disallow-temp-dir", "--allow-all-paths",
        "--disable-builtin-mcps", "--no-custom-instructions",
        "--share", str(Path("D:/x/session.md")),
    ]
    assert tuple(args[7:13]) == SANDBOX_FLAGS


def test_args_in_mode_off():
    args = copilot_args(
        prompt_file=Path("D:/Ana Maria/proiect ş/prompt.md"),
        model=None,
        mode=Open(add_dirs=[Path("D:/a b"), Path("D:/c")], deny_writes=["D:/a b/soul.md"]),
        share_file=Path("D:/x/session.md"),
    )
    assert args == [
        "-p", PROMPT_POINTER.format(path=Path("D:/Ana Maria/proiect ş/prompt.md")),
        "--output-format", "json", "--no-ask-user", "--no-color", "--allow-all-tools",
        "--no-sandbox",
        "--add-dir", str(Path("D:/a b")), "--add-dir", str(Path("D:/c")),
        "--deny-tool", "write(D:/a b/soul.md)",
        "--share", str(Path("D:/x/session.md")),
    ]


def test_args_with_a_model():
    args = copilot_args(prompt_file=Path("p.md"), model="gpt-5", mode=Open(), share_file=Path("s.md"))
    assert args[-2:] == ["--model", "gpt-5"]


async def test_events_in_order(project, tmp_path):
    seen = Collector()
    actions = [
        message("Reading the input."),
        {"emit": {"type": "tool.execution_start", "data": {"toolName": "shell", "arguments": {"command": "dir"}}}},
        {"emit": {"type": "result", "data": {"content": "All done."}}},
    ]
    run = await run_fake(project, tmp_path, actions, on_event=seen)
    assert [e.kind for e in seen.events] == ["message", "tool", "final"]
    assert run.exit_code == 0 and not run.timed_out
    assert run.final == "All done." and run.last_message == "Reading the input."
    assert run.stderr == ""


async def test_the_fake_sees_the_args_and_writes_the_share_file(project, tmp_path):
    run = await run_fake(project, tmp_path, [message("hi")])
    assert run.exit_code == 0, run.stderr
    assert json.loads((project / "argv.json").read_text(encoding="utf-8")) == args_for(project)
    assert (project / "session.md").read_text(encoding="utf-8").startswith("# Fake Copilot session")


async def test_no_final_message_is_none(project, tmp_path):
    run = await run_fake(project, tmp_path, [{"emit": {"type": "result", "data": {}}}])
    assert run.final is None and run.last_message is None


async def test_raw_lines_pass_through(project, tmp_path):
    seen = Collector()
    await run_fake(project, tmp_path, [{"emit": {"type": "session.usage", "data": {}}}], on_event=seen)
    assert [e.kind for e in seen.events] == ["raw"]


async def test_exit_code_and_stderr(project, tmp_path):
    run = await run_fake(project, tmp_path, [{"stderr": "not logged in ş"}, {"exit": 3}])
    assert run.exit_code == 3 and not run.timed_out
    assert "not logged in ş" in run.stderr


async def test_stderr_is_capped(project, tmp_path):
    run = await run_fake(project, tmp_path, [{"stderr": "x" * 200_000}])
    assert len(run.stderr.encode("utf-8")) <= 64 * 1024


async def test_an_error_in_on_event_is_raised_after_the_run_ends(project, tmp_path):
    async def broken(event: CopilotEvent) -> None:
        raise RuntimeError("the log is full")

    with pytest.raises(RuntimeError, match="the log is full"):
        await run_fake(project, tmp_path, [message("a"), message("b")], on_event=broken)


async def test_the_fake_refuses_a_prompt_file_that_does_not_exist(project, tmp_path):
    run = await run_fake(project, tmp_path, [], args=args_for(project, prompt="absent.md"))
    assert run.exit_code == 2 and "does not name an existing file" in run.stderr


async def test_path_has_venv_first(project, tmp_path):
    seen = Collector()
    await run_fake(project, tmp_path, [{"shell": ["where", "python"]}], on_event=seen)
    output = next(e for e in seen.events if e.kind == "output")
    assert Path(output.text.splitlines()[0].strip()).parent == REPO / ".venv" / "Scripts"


async def test_the_shell_of_copilot_gets_the_python_variables_of_the_venv(project, tmp_path):
    """As a script gets them (`venv_env`): VIRTUAL_ENV, no .pyc files, and
    no package index, so a `pip install` cannot download into the venv that
    Wocai runs in (ruling R34, F2 and F8)."""
    seen = Collector()
    code = (
        "import os; print(*(os.environ.get(n) for n in "
        "('VIRTUAL_ENV', 'PYTHONDONTWRITEBYTECODE', 'PIP_NO_INDEX', 'PYTHONUTF8')), sep='|')"
    )
    await run_fake(project, tmp_path, [{"shell": ["python", "-c", code]}], on_event=seen)
    output = next(e for e in seen.events if e.kind == "output")
    assert output.text.strip().split("|") == [str(VENV_SCRIPTS.parent), "1", "1", "1"]


def child_pid(project: Path) -> int:
    return int((project / "child.pid").read_text())


async def test_time_limit_kills_tree(project, tmp_path):
    started = time.monotonic()
    run = await run_fake(project, tmp_path, [{"child_sleep": 60}, {"sleep": 60}], time_limit_s=3)
    assert run.timed_out and run.exit_code is None
    assert time.monotonic() - started < 30
    assert not alive(child_pid(project))


async def test_cancel_kills_tree(project, tmp_path):
    script = write_script(tmp_path, [{"child_sleep": 60}, {"sleep": 60}])
    task = asyncio.ensure_future(
        runner().run(
            cwd=project, args=args_for(project), env=fake_env(script),
            time_limit_s=120, on_event=Collector(),
        )
    )
    deadline = time.monotonic() + 20
    while not (project / "child.pid").exists() and time.monotonic() < deadline:
        await asyncio.sleep(0.1)
    pid = child_pid(project)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not alive(pid)


async def test_a_child_that_outlives_a_normal_exit_is_killed(project, tmp_path):
    run = await run_fake(project, tmp_path, [{"child_sleep": 60}])
    assert run.exit_code == 0 and not run.timed_out
    assert not alive(child_pid(project))


async def test_missing_copilot(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(CopilotMissing, match="Copilot CLI was not found"):
        await CopilotRunner(command=None, venv_scripts=VENV_SCRIPTS).run(
            cwd=tmp_path, args=[], env={}, time_limit_s=5, on_event=Collector()
        )


async def test_a_command_that_does_not_exist_is_missing(tmp_path):
    with pytest.raises(CopilotMissing):
        await CopilotRunner(command=(str(tmp_path / "nope.exe"),), venv_scripts=VENV_SCRIPTS).run(
            cwd=tmp_path, args=[], env={}, time_limit_s=5, on_event=Collector()
        )


SHIM = """@ECHO off
GOTO start
:find_dp0
SET dp0=%~dp0
EXIT /b
:start
SETLOCAL
CALL :find_dp0
IF EXIST "%dp0%\\node.exe" (
  SET "_prog=%dp0%\\node.exe"
) ELSE (
  SET "_prog=node"
)
endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  "%dp0%\\node_modules\\@github\\copilot\\index.js" %*
"""


def test_a_cmd_shim_is_run_as_node_and_its_index(tmp_path, monkeypatch):
    index = tmp_path / "node_modules" / "@github" / "copilot" / "index.js"
    index.parent.mkdir(parents=True)
    index.write_text("", encoding="utf-8")
    (tmp_path / "node.exe").write_bytes(b"")
    (tmp_path / "copilot.cmd").write_text(SHIM, encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path))
    assert resolve_command(None) == [str(tmp_path / "node.exe"), str(index)]


def test_a_cmd_shim_without_an_index_is_refused(tmp_path, monkeypatch):
    (tmp_path / "copilot.cmd").write_text("@echo off\r\necho hi\r\n", encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(CopilotUnavailable, match="set its path in Settings"):
        resolve_command(None)


def test_a_cmd_shim_that_cannot_be_read_is_unavailable(tmp_path, monkeypatch):
    (tmp_path / "copilot.cmd").write_text(SHIM, encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path))

    def unreadable(self, *args, **kwargs):
        raise PermissionError("access denied")

    monkeypatch.setattr(Path, "read_text", unreadable)
    with pytest.raises(CopilotUnavailable, match="cannot be read.*access denied"):
        resolve_command(None)
