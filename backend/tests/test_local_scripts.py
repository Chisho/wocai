"""The local script executor (copilot-local design §8.2 "Script runs"): a
script runs as a subprocess of the venv's Python, in its cwd, under a time
limit and an output cap. The real executor and real processes: no fake."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

import wocai
from wocai.runtime.scripts import LocalScriptExecutor, ScriptLimits

REPO = Path(wocai.__file__).parents[2]
VENV_SCRIPTS = REPO / ".venv" / "Scripts"
LIMITS = ScriptLimits(timeout_s=30, output_cap_bytes=65_536)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "Ana Maria" / "proiect ştiinţific"
    (root / "run").mkdir(parents=True)
    return root


@pytest.fixture
def executor() -> LocalScriptExecutor:
    return LocalScriptExecutor(venv_scripts=VENV_SCRIPTS)


def script(project: Path, text: str) -> Path:
    path = project / "tool.py"
    path.write_text(text, encoding="utf-8")
    return path


async def run(executor, project: Path, path: Path, *, args=(), limits=LIMITS):
    return await executor.run(
        project_root=project, script=path, cwd=project / "run", args=list(args), limits=limits
    )


async def test_runs_with_venv_python(executor, project):
    result = await run(executor, project, script(project, "import sys\nprint(sys.executable)\n"))
    assert result.exit_code == 0, result.stderr
    assert Path(result.stdout.strip()).is_relative_to(REPO / ".venv")


async def test_cwd_and_args(executor, project):
    path = script(project, "import os, sys\nprint(os.getcwd())\nprint(sys.argv[1:])\n")
    result = await run(executor, project, path, args=["a b", "ţ"])
    assert result.exit_code == 0, result.stderr
    cwd, argv = result.stdout.splitlines()
    assert Path(cwd) == project / "run"
    assert argv == "['a b', 'ţ']"


async def test_a_crash_is_a_result_with_the_traceback(executor, project):
    result = await run(executor, project, script(project, "raise ValueError('deliberate crash')\n"))
    assert result.exit_code == 1 and not result.timed_out and not result.killed
    assert "ValueError: deliberate crash" in result.stderr


def _alive(pid: int) -> bool:
    listing = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
        capture_output=True, text=True, check=True,
    ).stdout
    return f'"{pid}"' in listing


async def test_timeout_kills_tree(executor, project):
    path = script(
        project,
        "import pathlib, subprocess, sys, time\n"
        "child = (\n"
        "    \"import os, pathlib, time; \"\n"
        "    \"pathlib.Path('child.pid').write_text(str(os.getpid())); time.sleep(60)\"\n"
        ")\n"
        "subprocess.Popen([sys.executable, '-c', child])\n"
        "time.sleep(60)\n",
    )
    started = time.monotonic()
    result = await run(executor, project, path, limits=ScriptLimits(timeout_s=1, output_cap_bytes=4096))
    assert time.monotonic() - started < 20
    assert result.timed_out is True and result.killed is True
    assert result.exit_code is None
    pid_file = project / "run" / "child.pid"
    assert pid_file.is_file(), "the child did not start within the time limit"
    pid = int(pid_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not _alive(pid), f"the child {pid} is still running"


async def test_output_cap(executor, project):
    cap = 65_536
    path = script(project, "import sys\nsys.stdout.write('x' * 200 * 1024)\n")
    result = await run(executor, project, path, limits=ScriptLimits(timeout_s=30, output_cap_bytes=cap))
    assert result.exit_code == 0
    assert result.stdout_truncated is True and result.stderr_truncated is False
    assert len(result.stdout) <= cap
    assert "[wocai: output truncated" in result.stdout


async def test_env_has_systemroot(executor, project):
    path = script(project, "import os\nprint(os.environ['SYSTEMROOT'])\n")
    result = await run(executor, project, path)
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip()


async def test_the_venv_scripts_come_first_on_the_path(executor, project):
    path = script(project, "import os\nprint(os.environ['PATH'].split(os.pathsep)[0])\n")
    result = await run(executor, project, path)
    assert Path(result.stdout.strip()) == VENV_SCRIPTS


async def test_non_ascii_output_reaches_the_result(executor, project):
    result = await run(executor, project, script(project, "print('raport ştiinţific')\n"))
    assert result.exit_code == 0, result.stderr
    # Intact: print() writes CRLF on Windows, and the record keeps it.
    assert result.stdout == "raport ştiinţific\r\n"


async def test_a_python_that_cannot_start_raises(project, tmp_path):
    from wocai.runtime.scripts import ScriptStartError

    missing = LocalScriptExecutor(venv_scripts=tmp_path / "no-venv" / "Scripts")
    with pytest.raises(ScriptStartError, match="no-venv"):
        await run(missing, project, script(project, "print(1)\n"))


SLEEPING_CHILD = (
    "import pathlib, subprocess, sys, time\n"
    "child = (\n"
    "    \"import os, pathlib, time; \"\n"
    "    \"pathlib.Path('child.pid').write_text(str(os.getpid())); time.sleep(60)\"\n"
    ")\n"
    "subprocess.Popen([sys.executable, '-c', child])\n"
    "while not pathlib.Path('child.pid').exists():\n"
    "    time.sleep(0.05)\n"
    "print('ready', flush=True)\n"
    "time.sleep(60)\n"
)


async def test_a_cancel_kills_the_tree_then_goes_on(executor, project):
    import asyncio

    task = asyncio.create_task(run(executor, project, script(project, SLEEPING_CHILD)))
    pid_file = project / "run" / "child.pid"
    async with asyncio.timeout(20):
        while not pid_file.is_file() or not pid_file.read_text(encoding="utf-8"):
            await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    pid = int(pid_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not _alive(pid), f"the child {pid} is still running"


async def test_a_child_that_holds_the_output_after_the_script_ended_is_reported(executor, project):
    """The script ends at once; its child keeps the pipes open for 4 s. At
    the time limit the executor stops reading and says why. The script's
    own exit code stays."""
    path = script(
        project,
        "import subprocess, sys\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(4)'])\n"
        "print('started')\n",
    )
    result = await run(executor, project, path, limits=ScriptLimits(timeout_s=1, output_cap_bytes=4096))
    assert result.exit_code == 0 and result.killed is True and result.timed_out is False
    assert result.stdout.startswith("started")
    assert "still held its output after the script ended" in result.stderr
